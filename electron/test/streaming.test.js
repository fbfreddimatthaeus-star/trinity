"use strict";

// Regressionstests für Block A1 (Token-Streaming) im Haupt-HUD-Renderer
// (electron/renderer/app.js). Statische Quellcode-Analyse, gleiches Muster
// wie builder-mode.test.js — kein echtes DOM/Electron nötig. Ausführen:
// npm test (bzw. node --test) im Ordner electron/

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const ROOT = path.join(__dirname, "..");
const appSrc = fs.readFileSync(path.join(ROOT, "renderer", "app.js"), "utf-8");

function has(source, pattern) {
  return pattern.test(source);
}

describe("app.js — Token-Streaming (Block A1)", () => {
  it("behandelt den neuen WS-Nachrichtentyp stream_chunk", () => {
    assert.ok(has(appSrc, /data\.type\s*===\s*["']stream_chunk["']/));
    assert.ok(has(appSrc, /function\s+handleStreamChunk/));
  });

  it("legt pro stream_id genau eine Bubble an und hängt Deltas live an (kein Neuaufbau je Chunk)", () => {
    assert.ok(has(appSrc, /activeStreams/), "activeStreams-Map zum Nachverfolgen offener Streams fehlt");
    assert.ok(has(appSrc, /el\.textContent\s*\+=\s*data\.text/), "Delta muss angehängt, nicht ersetzt werden");
  });

  it("leert die Bubble bei reset (B8: ein Modell scheiterte mitten im Stream) und legt dafür keine neue an", () => {
    assert.ok(has(appSrc, /if \(data\.reset\) \{\s*\r?\n\s*if \(el\) el\.textContent = "";\s*\r?\n\s*return;/));
    const fn = appSrc.slice(appSrc.indexOf("function handleStreamChunk"));
    assert.ok(fn.indexOf("data.reset") < fn.indexOf("appendMessage("), "reset muss vor dem Anlegen einer Bubble greifen");
  });

  it("finalisiert eine gestreamte Bubble über die abschließende message-Nachricht statt eine zweite anzulegen", () => {
    assert.ok(has(appSrc, /function\s+handleMessage/));
    assert.ok(has(appSrc, /activeStreams\.has\(data\.stream_id\)/));
    assert.ok(has(appSrc, /activeStreams\.delete\(data\.stream_id\)/));
  });

  it("appendMessage bleibt der einzige Ort, der eine neue Bubble erzeugt (kein Streaming-Sonderpfad daneben)", () => {
    assert.equal((appSrc.match(/function\s+appendMessage/g) || []).length, 1);
  });

  it("ruft nie eval/Function/document.write auf (unverändert seit builder-mode.test.js, hier erneut für den neuen Code geprüft)", () => {
    assert.ok(!has(appSrc, /\beval\s*\(/));
    assert.ok(!has(appSrc, /new\s+Function\s*\(/));
    assert.ok(!has(appSrc, /document\.write\s*\(/));
  });
});
