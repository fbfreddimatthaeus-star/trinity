"use strict";

// 2026-11-11 (Coding im Terminal): Settings → Dateizugriff — Ordner freigeben, Ändern/Cloud je Ordner, entziehen.

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const panels = fs.readFileSync(path.join(__dirname, "..", "renderer", "panels.js"), "utf8");

describe("Settings: Dateizugriff", () => {
  it("hört auf die Antworten des Backends und fragt beim Öffnen nach dem Stand", () => {
    assert.match(panels, /"file_access_info", "file_access_saved"[,\]]/);
    assert.match(panels, /ctx\.send\(\{ type: "file_access_get" \}\);/);
    assert.match(panels, /section\("Dateizugriff"/);
  });

  it("Schalter ändern nur die eine Regel, Freigeben startet immer mit nur lesen und ohne Cloud", () => {
    assert.match(panels, /type: "file_access_add", path: folder\.path, write: folder\.write, cloud: folder\.cloud, \.\.\.patch/);
    assert.match(panels, /type: "file_access_add", path: input\.value\.trim\(\), write: false, cloud: false/);
    assert.match(panels, /type: "file_access_remove", path: folder\.path/);
  });
});

describe("Settings: Selbstentwicklung (Git bei Bedarf)", () => {
  it("fragt den Stand ab und lädt Git nur nach Bestätigung", () => {
    assert.match(panels, /"git_info", "git_install_progress", "git_install_result"[,\]]/);
    assert.match(panels, /ctx\.send\(\{ type: "git_status" \}\);/);
    assert.match(panels, /if \(!window\.confirm\(`Git for Windows[^`]*`\)\) return;\s*status\(settingsRefs\.gitStatus, "Lade Git …"\);\s*ctx\.send\(\{ type: "git_install" \}\);/);
  });
});


describe("Settings: Updates (Setup-Installation)", () => {
  it("sucht beim Öffnen, lädt nur nach Bestätigung und zeigt die Adresse als geprüftes Textfeld", () => {
    assert.match(panels, /"update_info", "update_progress", "update_result", "confirm_cancelled"\]/);
    assert.match(panels, /ctx\.send\(\{ type: "update_check" \}\);/);
    // Marketplace 3b: die Rückfrage (mit eigenen Änderungen und Inkompatiblem) stellt das Backend als confirm_offer,
    // Electron Main zeigt sie (backend/tests/test_confirm_gate.py, electron/test/confirm-critical.test.js)
    assert.doesNotMatch(panels, /window\.confirm\(`\$\{warn\}/);
    assert.match(panels, /status\(settingsRefs\.updateStatus, "Prüfe Update …"\);\s*ctx\.send\(\{ type: "update_install" \}\);/);
    assert.match(panels, /data\.action === "update_install"\) status\(settingsRefs\.updateStatus, "Abgebrochen\."\)/);
    assert.match(panels, /"update\.url": \["Update-Adresse"/);
  });

  // Schritt 21 (27.5, 27.6): Kanal, Backup vor dem Update, Vorversion, Lizenz und Ergebnis des letzten Updates
  it("geht nur nach Bestätigung zur Vorversion zurück und zeigt Lizenz, Kanal und das letzte Ergebnis", () => {
    assert.match(panels, /if \(current && info\.previous\)[\s\S]{0,600}ctx\.send\(\{ type: "update_install", target: "previous" \}\);/);
    assert.match(panels, /"update\.channel": \["Update-Kanal"/);
    assert.match(panels, /"update\.backup_before": \["Backup vor dem Update"/);
    // Schritt 22 (27.6): Änderungsnotizen, Kompatibilität mit eigenen Erweiterungen und Agenten, tägliche Prüfung
    assert.match(panels, /"update\.auto_check": \["Täglich nach Updates suchen"/);
    assert.match(panels, /info\.notes[\s\S]{0,200}Was ist neu:/);
    assert.match(panels, /compatLine\(info\.compat, info\.incompatible\)/);
    assert.match(panels, /compatLine\(info\.previous_compat, info\.previous_incompatible\)/);
    assert.match(panels, /`Lizenz: \$\{info\.license\}`/);
    assert.match(panels, /info\.last_update\.message/);
    assert.match(panels, /data\.text \|\| `Lade Update … \$\{data\.percent\} %`/);
  });
});
