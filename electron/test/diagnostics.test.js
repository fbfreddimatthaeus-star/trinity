"use strict";

// B4 (2026-09-26): Diagnose-Paket aus dem Settings-Panel. Statische Prüfung wie
// panels.test.js; das Paket selbst prüft backend/tests/test_diagnostics_service.py.

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const ROOT = path.join(__dirname, "..");
const panels = fs.readFileSync(path.join(ROOT, "renderer", "panels.js"), "utf-8");
const backend = fs.readFileSync(path.join(ROOT, "..", "backend", "main.py"), "utf-8");

describe("Settings-Panel: Diagnose-Paket", () => {
  it("Knopf schickt diagnostics_create, der Ordner-Knopf diagnostics_open — beide mit Backend-Handler", () => {
    assert.match(panels, /text: "Diagnose-Paket erstellen"/);
    for (const type of ["diagnostics_create", "diagnostics_open"]) {
      assert.match(panels, new RegExp(`ctx\\.send\\(\\{ type: "${type}" \\}\\)`), type);
      assert.match(backend, new RegExp(`"${type}":\\s*"_ws_`), `Backend-Handler für ${type} fehlt`);
    }
  });

  it("hört auf diagnostics_result und zeigt 'Ordner öffnen' erst nach Erfolg", () => {
    assert.match(panels, /messages: \["settings_info", "settings_saved", "diagnostics_result"[,\]]/);
    assert.match(panels, /diagOpen\.hidden = true;/);
    assert.match(panels, /settingsRefs\.diagOpen\.hidden = !data\.ok;/);
  });
});

// 2026-11-22 (Nutzer: „ich kann Trinity nicht hören“): Ausgabegerät + Testsatz im Settings-Panel
describe("Settings-Panel: Ausgabegerät der Stimme", () => {
  it("Knopf „Stimme testen“ schickt tts_test, das Panel zeigt tts_test_result, leer heißt Windows-Standard", () => {
    assert.match(panels, /text: "Stimme testen"/);
    assert.match(panels, /ctx\.send\(\{ type: "tts_test" \}\)/);
    assert.match(backend, /"tts_test":\s*"_ws_tts_test"/);
    assert.match(panels, /"dev_mode_result", "tts_test_result",/);
    assert.match(panels, /data\.type === "tts_test_result"/);
    assert.match(panels, /"tts\.output_device" \? "Windows-Standard"/);
  });
});
