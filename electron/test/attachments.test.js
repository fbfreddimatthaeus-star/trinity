"use strict";

// Dateien im Chat (2026-10-27): Prüfung und Base64-Umwandlung laufen direkt in Node; die Verdrahtung
// in app.js/index.html/main.js wird wie in den übrigen Renderer-Tests statisch geprüft. Das echte
// Zusammenspiel (Knopf, Drag & Drop, Strg+V gegen das Backend) prüft cdp_check.py --attach.

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const ROOT = path.join(__dirname, "..");
const Attach = require(path.join(ROOT, "renderer", "attachments.js"));
const appSrc = fs.readFileSync(path.join(ROOT, "renderer", "app.js"), "utf-8");
const htmlSrc = fs.readFileSync(path.join(ROOT, "renderer", "index.html"), "utf-8");
const mainSrc = fs.readFileSync(path.join(ROOT, "main.js"), "utf-8");
const preloadSrc = fs.readFileSync(path.join(ROOT, "preload.js"), "utf-8");
const helperSrc = fs.readFileSync(path.join(ROOT, "renderer", "attachments.js"), "utf-8");
const MB = 1024 * 1024;

describe("Dateien im Chat — Prüfung vor dem Senden", () => {
  it("nimmt passende Dateien an und nennt für den Rest den Grund", () => {
    const { accepted, rejected } = Attach.checkFiles([], [
      { name: "notizen.md", size: 1200 },
      { name: "leer.txt", size: 0 },
      { name: "riesig.pdf", size: 25 * MB },
    ]);
    assert.deepEqual(accepted.map((f) => f.name), ["notizen.md"]);
    assert.deepEqual(rejected.map((r) => r.name), ["leer.txt", "riesig.pdf"]);
    assert.match(rejected[1].reason, /zu groß \(25,0 MB, höchstens 20 MB\)/);
  });

  it("höchstens drei Dateien und 30 MB zusammen — auch über mehrere Ablagen hinweg", () => {
    const pending = [{ name: "a.txt", size: 10 }, { name: "b.txt", size: 10 }];
    const more = Attach.checkFiles(pending, [{ name: "c.txt", size: 10 }, { name: "d.txt", size: 10 }]);
    assert.deepEqual(more.accepted.map((f) => f.name), ["c.txt"]);
    assert.match(more.rejected[0].reason, /höchstens 3 Dateien/);
    const big = Attach.checkFiles([{ name: "x.pdf", size: 18 * MB }], [{ name: "y.pdf", size: 15 * MB }]);
    assert.equal(big.accepted.length, 0);
    assert.match(big.rejected[0].reason, /zusammen mit den anderen Dateien zu groß/);
  });

  it("Größen und Chip-Text wie im Backend (attachments.format_size)", () => {
    assert.equal(Attach.formatSize(512), "512 B");
    assert.equal(Attach.formatSize(12 * 1024), "12 KB");
    assert.equal(Attach.formatSize(1.5 * MB), "1,5 MB");
    assert.equal(Attach.chipLabel("bericht.pdf", 2048), "bericht.pdf (2 KB)");
  });

  it("Base64 stückweise — auch für Dateien über der Stückgröße und mit allen Bytewerten", () => {
    const bytes = new Uint8Array(70000).map((_, i) => i % 256);
    assert.equal(Attach.toBase64(bytes.buffer), Buffer.from(bytes).toString("base64"));
    const payload = Attach.payloadFor("a.bin", 3, Attach.toBase64(new Uint8Array([1, 2, 3])));
    assert.deepEqual(payload, { name: "a.bin", size: 3, data: "AQID" });
  });

  it("nur Datei-Drags zählen, interne Drags im HUD nicht", () => {
    assert.equal(Attach.hasFiles({ types: ["Files"], files: [] }), true);
    assert.equal(Attach.hasFiles({ types: ["text/plain"], files: [] }), false);
    assert.equal(Attach.hasFiles(null), false);
  });
});

describe("Dateien im Chat — Verdrahtung im HUD", () => {
  it("index.html: Büroklammer-Knopf, verstecktes Dateifeld, Chip-Leiste; attachments.js vor app.js", () => {
    assert.match(htmlSrc, /id="attach-btn"[^>]*aria-label="Datei anhängen"/);
    assert.match(htmlSrc, /<input id="attach-input" type="file" multiple hidden \/>/);
    assert.match(htmlSrc, /id="attach-bar" hidden/);
    assert.ok(htmlSrc.indexOf('src="attachments.js"') > 0);
    assert.ok(htmlSrc.indexOf('src="attachments.js"') < htmlSrc.indexOf('src="app.js"'));
  });

  it("app.js schickt Dateien mit der Nachricht und erlaubt dann leeren Text", () => {
    assert.match(appSrc, /send\(\{ type: "text", text, attachments \}\)/);
    assert.match(appSrc, /if \(!pendingFiles\.length\) \{\s*if \(!text\) return;/);
  });

  it("Drag & Drop verhindert die Navigation zur Datei, Einfügen nimmt Dateien aus der Zwischenablage", () => {
    assert.match(appSrc, /addEventListener\("drop", \(e\) => \{\s*if \(!Attach\?\.hasFiles\(e\.dataTransfer\)\) return;\s*e\.preventDefault\(\);/);
    assert.match(appSrc, /addEventListener\("dragover", \(e\) => \{\s*if \(!Attach\?\.hasFiles\(e\.dataTransfer\)\) return;\s*e\.preventDefault\(\);/);
    assert.match(appSrc, /addEventListener\("paste", \(e\) => \{\s*const files = e\.clipboardData\?\.files;/);
    assert.match(mainSrc, /mainWindow\.webContents\.on\("will-navigate", \(event\) => event\.preventDefault\(\)\);/);
  });

  it("aktive Datei aus dem Backend (WS attachments) mit ✕ -> attachments_clear", () => {
    assert.match(appSrc, /data\.type === "attachments"\) \{\s*activeFiles = Array\.isArray\(data\.items\) \? data\.items : \[\];/);
    assert.match(appSrc, /send\(\{ type: "attachments_clear" \}\)/);
  });

  it("kein innerHTML, kein eval, kein Pfad über den Preload (der Inhalt wird im Renderer gelesen)", () => {
    for (const src of [helperSrc, appSrc]) {
      assert.ok(!/\beval\s*\(/.test(src));
      for (const [, rhs] of src.matchAll(/\.innerHTML\s*=\s*([^;]+);/g)) assert.ok(/^(""|'')$/.test(rhs.trim()), rhs);
    }
    assert.ok(!/getPathForFile/.test(preloadSrc));
  });
});
