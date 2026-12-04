"use strict";

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const ROOT = path.join(__dirname, "..", "renderer");
const obsSrc = fs.readFileSync(path.join(ROOT, "panel-observability.js"), "utf-8");
const navSrc = fs.readFileSync(path.join(ROOT, "navigation-v2.js"), "utf-8");
const html = fs.readFileSync(path.join(ROOT, "index.html"), "utf-8");

describe("Observability-Panel im HUD", () => {
  it("registriert sich als Panel ohne innerHTML und fragt observability_get ab", () => {
    assert.match(obsSrc, /P\.register\("observability"/);
    assert.match(obsSrc, /ctx\.send\(\{ type: "observability_get" \}\)/);
    assert.doesNotMatch(obsSrc, /innerHTML/);
  });

  it("ist in navigation-v2 unter Agenten eingehängt und in index.html geladen", () => {
    assert.match(navSrc, /id: "observability", label: "Observability"/);
    assert.match(html, /<script src="panel-observability\.js"><\/script>/);
  });
});
