"use strict";

// Jede Electron- und Renderer-Datei muss sich parsen lassen (2026-11-18). Die übrigen Tests prüfen den
// Quelltext als Text und fangen einen Syntaxfehler nicht, z. B. ein doppeltes `const` in setup.js, das das
// ganze Setup lahmlegt. vm.Script parst nur, es führt nichts aus.

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const ROOT = path.join(__dirname, "..");
const files = [
  ...fs.readdirSync(ROOT).filter((name) => name.endsWith(".js")),
  ...fs.readdirSync(path.join(ROOT, "renderer")).filter((name) => name.endsWith(".js")).map((name) => path.join("renderer", name)),
];

describe("Syntax aller Electron- und Renderer-Dateien", () => {
  it("findet die Dateien", () => assert.ok(files.includes(path.join("renderer", "setup.js"))));
  for (const file of files) {
    it(file, () => {
      assert.doesNotThrow(() => new vm.Script(fs.readFileSync(path.join(ROOT, file), "utf8"), { filename: file }));
    });
  }
});
