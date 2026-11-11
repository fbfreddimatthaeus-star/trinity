"use strict";

// 2026-11-11 (Coding im Terminal): Settings → Dateizugriff — Ordner freigeben, Ändern/Cloud je Ordner, entziehen.

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const panels = fs.readFileSync(path.join(__dirname, "..", "renderer", "panels.js"), "utf8");

describe("Settings: Dateizugriff", () => {
  it("hört auf die Antworten des Backends und fragt beim Öffnen nach dem Stand", () => {
    assert.match(panels, /"file_access_info", "file_access_saved"\]/);
    assert.match(panels, /ctx\.send\(\{ type: "file_access_get" \}\);/);
    assert.match(panels, /section\("Dateizugriff"/);
  });

  it("Schalter ändern nur die eine Regel, Freigeben startet immer mit nur lesen und ohne Cloud", () => {
    assert.match(panels, /type: "file_access_add", path: folder\.path, write: folder\.write, cloud: folder\.cloud, \.\.\.patch/);
    assert.match(panels, /type: "file_access_add", path: input\.value\.trim\(\), write: false, cloud: false/);
    assert.match(panels, /type: "file_access_remove", path: folder\.path/);
  });
});
