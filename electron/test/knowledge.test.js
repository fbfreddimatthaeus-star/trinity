"use strict";

// 2026-11-21 (Zieldatei 40, PROTOTYP): Memory-Panel → Wissenszentrale — Quellen mit Rechten, Einlesen, Suche, Original öffnen.

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const panels = fs.readFileSync(path.join(__dirname, "..", "renderer", "panels.js"), "utf8");
const main = fs.readFileSync(path.join(__dirname, "..", "..", "backend", "main.py"), "utf8");

function knowledgeBlock() {
  const start = panels.indexOf("let knowledgeRefs = null;");
  const end = panels.indexOf('register("memory", {');
  assert.ok(start > 0 && end > start, "Wissenszentrale-Teil im Memory-Panel fehlt");
  return panels.slice(start, end);
}

describe("Memory-Panel: Wissenszentrale", () => {
  it("jeder gesendete knowledge_*-Typ hat einen Handler im Backend", () => {
    const sent = new Set([...panels.matchAll(/type: "(knowledge_[a-z]+)"/g)].map((m) => m[1]));
    for (const type of ["knowledge_get", "knowledge_add", "knowledge_remove", "knowledge_rights",
      "knowledge_scan", "knowledge_search", "knowledge_open"]) {
      assert.ok(sent.has(type), `${type} wird nicht gesendet`);
    }
    for (const type of sent) {
      assert.match(main, new RegExp(`"${type}": "_ws_${type}"`), `kein Backend-Handler für ${type}`);
      assert.match(main, new RegExp(`async def _ws_${type}\\(`), `Methode _ws_${type} fehlt`);
    }
  });

  it("hört auf die Antworten, fragt beim Öffnen nach dem Stand und steht zwischen Lebensbereichen und Ordnern", () => {
    assert.match(panels, /"knowledge_info", "knowledge_saved", "knowledge_scanned", "knowledge_results", "knowledge_opened"\]/);
    assert.match(panels, /ctx\.send\(\{ type: "knowledge_get" \}\);/);
    assert.match(panels, /knowledgeSection\(ctx\),\s*section\("Ordner", \[folders\]\)/);
  });

  it("Entfernen nur nach Bestätigung, Öffnen nur über die Dokument-Nummer", () => {
    const block = knowledgeBlock();
    assert.match(block, /if \(window\.confirm\([^)]*\)\) ctx\.send\(\{ type: "knowledge_remove", id: source\.id \}\)/);
    assert.match(block, /ctx\.send\(\{ type: "knowledge_open", id: item\.id \}\)/);
    assert.doesNotMatch(block, /knowledge_open", (path|target)/);
  });

  it("baut alles mit h()/textContent — kein innerHTML, kein eval", () => {
    const block = knowledgeBlock();
    assert.doesNotMatch(block, /innerHTML|outerHTML|insertAdjacentHTML|\beval\(|new Function/);
  });
});
