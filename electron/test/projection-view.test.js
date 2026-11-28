"use strict";

// Sicherheits-Regressionstests für die Viewer (renderer/projection-view.js), die der Workspace im HUD nutzt
// (Anhang E.6). Bis 2026-11-28 standen sie in trinity-display.test.js; das Ambient Display ist auf
// Nutzer-Anweisung entfernt, die Viewer und ihre Prüfungen bleiben.

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const ROOT = path.join(__dirname, "..");
const projectionSrc = fs.readFileSync(path.join(ROOT, "renderer", "projection-view.js"), "utf-8");
const builderViewSrc = fs.readFileSync(path.join(ROOT, "renderer", "builder-view.js"), "utf-8");

describe("Viewer (projection-view.js) rendern sicher", () => {
  it("baut Inhalte nur über createElement/DOMPurify, nie über innerHTML", () => {
    assert.ok(!/\.innerHTML\s*=|\.outerHTML\s*=|insertAdjacentHTML|document\.write\s*\(/.test(projectionSrc));
    assert.ok(!/\beval\s*\(|new\s+Function\s*\(/.test(projectionSrc));
    assert.ok(/createElement\(\s*["']img["']/.test(projectionSrc) || /el\(\s*["']img["']/.test(projectionSrc),
      "erwartet ein per createElement gebautes <img>");
    // seit 2026-11-28 keine eingebetteten Seiten, Karten oder Videos mehr (Fremdinhalte, Ambient Display entfernt)
    assert.ok(!/createElement\(\s*["'](iframe|video)["']/.test(projectionSrc), "kein <iframe>/<video> mehr im Viewer");
    assert.ok(!/FRAME_SANDBOX|SKETCHFAB_RE|TILE_HOSTS|embed_url|leaflet/i.test(projectionSrc));
    for (const gone of ["webpage(", "map(body", "video(body"]) assert.ok(!projectionSrc.includes(gone), gone);
  });

  it("validiert die Bildquelle vor der Zuweisung (nur data:image/…, nie file:/UNC)", () => {
    assert.ok(projectionSrc.includes("const SAFE_IMAGE_RE = /^data:image\\/(png|jpeg|webp|gif|svg\\+xml);base64,"),
      "erwartet eine Validierung der Bild-Data-URL vor der Zuweisung");
    assert.match(projectionSrc, /if \(!SAFE_IMAGE_RE\.test\(String\(src \|\| ""\)\)\) \{/);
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
    assert.ok(entries.length >= 12, `erwartet alle Bibliotheken mit Hash, gefunden: ${entries.length}`);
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
    // Lizenzen neben jeder Bibliothek
    for (const dir of new Set(entries.map(([, , rel]) => rel.split("/")[1]))) {
      assert.ok(fs.existsSync(path.join(ROOT, "renderer", "vendor", dir, "LICENSE.txt")), `Lizenz fehlt: ${dir}`);
    }
  });

  it("Vega läuft mit dem Ausdrucks-Interpreter (kein eval, kein unsafe-eval nötig)", () => {
    assert.match(projectionSrc, /ast: true, expr: window\.vega\.expressionInterpreter/);
  });

  it("die Warteschlange sendet ihre Steuerbefehle, der Builder-Graph projiziert den angeklickten Knoten", () => {
    for (const control of ["projection_next", "projection_show", "projection_remove"]) {
      assert.ok(projectionSrc.includes(`type: "${control}"`), `Warteschlange sendet ${control} nicht`);
    }
    assert.match(builderViewSrc, /sendFn\?\.\(\{ type: "project_node", node_id: selectedId/);
  });
});
