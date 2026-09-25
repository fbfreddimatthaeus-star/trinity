"use strict";

// Tests für Beta-Vorbereitung Block 3: Modell-Label und Token-Zahl unter der Antwort (3.2/3.3)
// und der Ladebildschirm (3.1). Die Formatierung läuft direkt in Node; die Verdrahtung in
// app.js/index.html wird wie in den übrigen Renderer-Tests statisch geprüft (das echte
// Zusammenspiel im laufenden Electron deckt das Szenario-Skript ab, siehe STATUS.md).

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const ROOT = path.join(__dirname, "..");
const { format } = require(path.join(ROOT, "renderer", "answer-meta.js"));
const appSrc = fs.readFileSync(path.join(ROOT, "renderer", "app.js"), "utf-8");
const htmlSrc = fs.readFileSync(path.join(ROOT, "renderer", "index.html"), "utf-8");
const orbSrc = fs.readFileSync(path.join(ROOT, "renderer", "orb.js"), "utf-8");
const metaSrc = fs.readFileSync(path.join(ROOT, "renderer", "answer-meta.js"), "utf-8");

describe("Beschriftung unter der Antwort — Formatierung", () => {
  it("Modell und Token-Zahl in einer Zeile, wie im Auftrag", () => {
    const meta = format({ model_label: "qwen2.5:14b · lokal", tokens: 240, tokens_in: 700 });
    assert.equal(meta.text, "qwen2.5:14b · lokal · ~240 Tokens");
    assert.equal(meta.title, "Antwort 240 Tokens · Eingabe (Frage + Gedächtnis) 700 Tokens");
  });

  it("Claude-Antworten tragen das API-Label", () => {
    assert.equal(format({ model_label: "claude-sonnet · API", tokens: 1200 }).text, "claude-sonnet · API · ~1200 Tokens");
  });

  it("nur das Label, wenn keine Token-Zahl mitkommt (ui.show_token_count aus)", () => {
    const meta = format({ model_label: "qwen2.5:14b · lokal" });
    assert.equal(meta.text, "qwen2.5:14b · lokal");
    assert.equal(meta.title, "");
  });

  it("nur die Token-Zahl, wenn kein Label mitkommt (ui.show_model_label aus)", () => {
    assert.equal(format({ tokens: 240, tokens_in: 700 }).text, "~240 Tokens");
  });

  it("keine Zeile, wenn das Backend nichts mitschickt (alte Backends, Fehlertexte, Orchestrator)", () => {
    for (const data of [null, undefined, {}, { text: "Hallo" }, "text", 42, { tokens: 0 }, { model_label: "  " }]) {
      assert.equal(format(data), null, JSON.stringify(data));
    }
  });

  it("nimmt nur echte Zahlen: keine Strings, keine negativen, keine unendlichen", () => {
    for (const tokens of ["240", true, -5, Infinity, NaN, null]) {
      assert.equal(format({ tokens }), null, String(tokens));
    }
    assert.equal(format({ model_label: "x · lokal", tokens: "240" }).text, "x · lokal");
  });

  it("rundet auf ganze Tokens und lässt den Tooltip weg, wenn die Aufteilung fehlt", () => {
    const meta = format({ tokens: 239.6 });
    assert.equal(meta.text, "~240 Tokens");
    assert.equal(meta.title, "");
    assert.equal(format({ tokens: 10, tokens_in: "7" }).title, "");
  });

  it("gibt fremden Text unverändert als Text zurück (kein HTML-Umbau)", () => {
    const hostile = '<img src=x onerror="alert(1)">';
    assert.equal(format({ model_label: hostile }).text, hostile);
  });
});

describe("Beschriftung — Verdrahtung", () => {
  it("answer-meta.js nutzt weder innerHTML noch eval", () => {
    assert.ok(!/\.innerHTML\s*=/.test(metaSrc));
    assert.ok(!/\beval\s*\(/.test(metaSrc));
  });

  it("index.html lädt answer-meta.js VOR app.js und stylt .msg-meta", () => {
    assert.ok(htmlSrc.indexOf('src="answer-meta.js"') > 0);
    assert.ok(htmlSrc.indexOf('src="answer-meta.js"') < htmlSrc.indexOf('src="app.js"'));
    assert.match(htmlSrc, /\.msg-meta\s*\{/);
  });

  it("app.js hängt die Zeile per textContent an — bei gestreamten UND bei normalen Antworten", () => {
    assert.match(appSrc, /function renderAnswerMeta\(bubble, data\)/);
    assert.match(appSrc, /line\.textContent\s*=\s*meta\.text/);
    assert.match(appSrc, /el\.textContent = data\.text;[^\n]*\r?\n\s*renderAnswerMeta\(el, data\)/);
    // 2026-09-25: im trinity-Zweig hängt zusätzlich renderFeedback (👍/👎) an.
    assert.match(appSrc, /const bubble = appendMessage\(data\.role, data\.text\);\s*\r?\n\s*if \(data\.role === "trinity"\) \{\s*\r?\n\s*renderAnswerMeta\(bubble, data\);/);
  });

  it("nur Trinitys Antworten bekommen die Zeile, nie die Nachricht des Nutzers", () => {
    assert.match(appSrc, /if \(data\.role === "trinity"\) \{\s*\r?\n\s*renderAnswerMeta\(bubble, data\);\s*\r?\n\s*renderFeedback\(bubble, data\);\s*\r?\n\s*\}/);
  });

  it("eine erneute Beschriftung ersetzt die alte statt sich zu stapeln", () => {
    assert.match(appSrc, /querySelectorAll\("\.msg-meta"\)\.forEach\(\(old\) => old\.remove\(\)\)/);
  });
});

describe("Ladebildschirm (3.1)", () => {
  it("index.html hat Orb, Titel 'Trinity startet...', Text, Spinner und Neustart-Knopf", () => {
    // Ende des Ladebildschirms = Schluss von #panel, danach folgen die Skripte
    // (bis 2026-09-23 stand dort ein Kommentar zu den 3D-CDN-Skripten).
    const screen = htmlSrc.match(/<div id="loading-screen"[^>]*>([\s\S]*?)<\/div>\s*<\/div>\s*\r?\n\s*<script/);
    assert.ok(screen, "#loading-screen fehlt");
    assert.match(screen[1], /<canvas id="loading-orb"/);
    assert.match(screen[1], /<div id="loading-title">Trinity startet\.\.\.<\/div>/);
    assert.match(screen[1], /id="loading-spinner"/);
    assert.match(screen[1], /id="loading-text"/);
    assert.match(screen[1], /<button[^>]*id="loading-action"[^>]*hidden/);
  });

  it("der Orb ist der aus dem Ambient Display und läuft im Ruhezustand (idle)", () => {
    assert.ok(htmlSrc.indexOf('src="orb.js"') > 0 && htmlSrc.indexOf('src="orb.js"') < htmlSrc.indexOf('src="app.js"'));
    assert.match(appSrc, /window\.TrinityOrb\(document\.getElementById\("loading-orb"\)\)/);
    assert.match(orbSrc, /let stateName = "idle"/);   // Standardzustand des Orbs
    assert.ok(!/loadingOrb\??\.setState/.test(appSrc), "der Ladebildschirm-Orb bleibt bewusst im Standardzustand idle");
  });

  it("orb.js kann angehalten werden, damit der Orb nach dem Start keine Rechenzeit mehr braucht", () => {
    assert.match(orbSrc, /if \(running\) requestAnimationFrame\(frame\)/);
    assert.match(orbSrc, /stop\(\)\s*\{\s*running = false;/);
    assert.match(appSrc, /loadingOrb\?\.stop\?\.\(\)/);
  });

  it("er verschwindet erst, wenn die Verbindung steht ('ok') — nicht bei connecting/timeout/restarting", () => {
    const body = appSrc.match(/function renderConnection\(extraText\) \{([\s\S]*?)\r?\n  \}\r?\n/);
    assert.ok(body, "renderConnection nicht gefunden");
    const ok = body[1].indexOf('if (status === "ok")');
    const hide = body[1].indexOf("hideLoadingScreen()");
    const show = body[1].indexOf("showLoadingScreen(status");
    assert.ok(ok >= 0 && hide > ok && hide < show, "hideLoadingScreen gehört in den ok-Zweig");
    assert.equal((body[1].match(/hideLoadingScreen\(\)/g) || []).length, 1, "nur EIN Ort blendet ihn aus");
  });

  it("nach der ersten Verbindung kommt er nie wieder (spätere Aussetzer nutzen das Banner)", () => {
    assert.match(appSrc, /let everConnected = false/);
    assert.match(appSrc, /if \(!everConnected && !loadingGone\)/);
    assert.match(appSrc, /everConnected = true;\s*\r?\n\s*banner\.hidden = true;\s*\r?\n\s*hideLoadingScreen\(\)/);
  });

  it("bleibt die Verbindung aus, zeigt er den Timeout-Text mit Neustart-Knopf statt den Weg dorthin zu verdecken", () => {
    const show = appSrc.match(/function showLoadingScreen\(status, text\) \{([\s\S]*?)\r?\n  \}\r?\n/);
    assert.ok(show, "showLoadingScreen nicht gefunden");
    assert.match(show[1], /loadingTitle\.hidden = status === "timeout"/);
    assert.match(show[1], /loadingSpinner\.hidden = status === "timeout"/);
    assert.match(show[1], /loadingAction\.hidden = !\(status === "timeout" && canRestart\)/);
    assert.match(show[1], /loadingText\.textContent = text/);
  });

  it("beide Neustart-Knöpfe tun dasselbe und sperren sich gegenseitig gegen Doppelklicks", () => {
    assert.match(appSrc, /bannerAction\.addEventListener\("click", requestBackendRestart\)/);
    assert.match(appSrc, /loadingAction\.addEventListener\("click", requestBackendRestart\)/);
    const fn = appSrc.match(/async function requestBackendRestart\(\) \{([\s\S]*?)\r?\n  \}\r?\n/);
    assert.ok(fn);
    assert.equal((fn[1].match(/loadingAction\.disabled = true/g) || []).length, 1);
    assert.equal((fn[1].match(/bannerAction\.disabled = true/g) || []).length, 1);
    assert.match(fn[1], /connection\.cancelRestart\(\)/);   // Neustart gescheitert -> Knopf wieder frei
  });

  it("er deckt das Fenster ab, blendet weich aus und blockiert danach keine Klicks", () => {
    assert.match(htmlSrc, /#loading-screen\s*\{[^}]*position:\s*absolute;\s*inset:\s*0/);
    assert.match(htmlSrc, /#loading-screen\.done\s*\{[^}]*opacity:\s*0;[^}]*pointer-events:\s*none/);
    assert.match(htmlSrc, /#loading-screen\[hidden\]\s*\{\s*display:\s*none/);
  });

  it("die Meldungstexte stammen aus derselben Quelle wie das Banner (keine zweite Fassung)", () => {
    assert.match(appSrc, /showLoadingScreen\(status, extraText \|\| MESSAGES\[status\]\)/);
  });

  it("app.js hält die Regeln der übrigen Renderer-Tests ein: WS nur lokal, kein eval, kein innerHTML mit Inhalt", () => {
    assert.match(appSrc, /WS_URL\s*=\s*["']ws:\/\/localhost:8765["']/);
    assert.ok(!/\beval\s*\(/.test(appSrc));
    for (const [, rhs] of appSrc.matchAll(/\.innerHTML\s*=\s*([^;]+);/g)) assert.ok(/^(""|'')$/.test(rhs.trim()), rhs);
  });
});
