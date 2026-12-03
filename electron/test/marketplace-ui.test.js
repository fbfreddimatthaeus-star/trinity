"use strict";

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const ROOT = path.join(__dirname, "..");
const MV = require(path.join(ROOT, "renderer", "marketplace-view.js"));
const read = (...parts) => fs.readFileSync(path.join(ROOT, ...parts), "utf-8");

describe("Marketplace UI (marketplace-view.js + panel-extensions.js)", () => {
  it("filterItems sucht über Name/Beschreibung/Herausgeber/Art und filtert nach Typ", () => {
    const items = [
      { id: "a", name: "Ordner-Zähler", kind: "tool", publisher: "Trinity Lab", description: "Zählt Dateien", source: "installed", status: "active" },
      { id: "b", name: "Theme-Kupfer", kind: "theme", publisher: "Design Team", description: "Farben", source: "catalog", update_available: true },
      { id: "c", name: "Wetter-Skill", kind: "skill", publisher: "Acme", description: "Prognose", source: "catalog" },
    ];

    assert.equal(MV.filterItems(items, "", "all").length, 3);
    assert.deepEqual(MV.filterItems(items, "", "installed").map((x) => x.id), ["a"]);
    assert.deepEqual(MV.filterItems(items, "", "catalog").map((x) => x.id), ["b", "c"]);
    assert.deepEqual(MV.filterItems(items, "", "updates").map((x) => x.id), ["b"]);

    assert.deepEqual(MV.filterItems(items, "trinity", "all").map((x) => x.id), ["a"]);
    assert.deepEqual(MV.filterItems(items, "prognose", "all").map((x) => x.id), ["c"]);
    assert.deepEqual(MV.filterItems(items, "theme", "catalog").map((x) => x.id), ["b"]);
  });

  it("catalogState behandelt loading, off, none/empty, offline, error/blocked und ready korrekt", () => {
    const loading = MV.catalogState({ loading: true, info: null });
    assert.equal(loading.state, "loading");
    assert.equal(loading.canInstall, false);

    const off = MV.catalogState({ loading: false, info: { status: "off" } });
    assert.equal(off.state, "off");
    assert.equal(off.canInstall, false);

    const empty = MV.catalogState({ loading: false, info: { status: "none", entries: [] } });
    assert.equal(empty.state, "empty");
    assert.equal(empty.canInstall, false);

    const offline = MV.catalogState({ loading: false, info: { status: "offline", message: "Offline" } });
    assert.equal(offline.state, "offline");
    assert.equal(offline.tone, "warn");
    assert.equal(offline.canInstall, false);

    const blocked = MV.catalogState({ loading: false, info: { status: "blocked", message: "Signatur ungültig" } });
    assert.equal(blocked.state, "error");
    assert.equal(blocked.tone, "err");
    assert.equal(blocked.canInstall, false);

    const ready = MV.catalogState({ loading: false, info: { status: "ok", entries: [{ id: "x" }] } });
    assert.equal(ready.state, "ready");
    assert.equal(ready.canInstall, true);
  });

  it("cardModel und detailModel decken alle §13-Felder inkl. Rechte-Diff ab", () => {
    const item = {
      id: "trinity.ordner-zaehler",
      name: "Ordner-Zähler",
      version: "1.0.0",
      channel: "internal",
      kind: "tool",
      publisher: "Trinity First Party",
      description: "Zählt Dateien in freigegebenen Ordnern.",
      license: "MIT",
      cost_note: "Kostenlos / lokal",
      permissions_detail: [{ name: "fs.read", purpose: "Dateianzahl lesen" }],
      data_access: ["~/Documents"],
      network: ["keins"],
      dependencies: ["core >= 1.0"],
      displaces: ["alt.zaehler"],
      sha256: "deadbeef",
      length: 4096,
      status: "active",
      runnable: true,
      update: {
        version: "1.1.0",
        permissions: ["fs.read", "fs.stat"],
      },
    };

    const cm = MV.cardModel(item);
    assert.equal(cm.title, "Ordner-Zähler");
    assert.equal(cm.kind, "tool");
    assert.equal(cm.verified, true);
    assert.equal(cm.runnable, true);
    assert.equal(cm.updateVersion, "1.1.0");

    const dm = MV.detailModel(item);
    assert.equal(dm.purpose, "Zählt Dateien in freigegebenen Ordnern.");
    assert.equal(dm.publisher.name, "Trinity First Party");
    assert.equal(dm.version.version, "1.0.0");
    assert.equal(dm.version.channel, "internal");
    assert.equal(dm.license.license, "MIT");
    assert.equal(dm.license.costNote, "Kostenlos / lokal");
    assert.deepEqual(dm.permissions, [{ name: "fs.read", purpose: "Dateianzahl lesen" }]);
    assert.deepEqual(dm.dataAccess, ["~/Documents"]);
    assert.deepEqual(dm.network, ["keins"]);
    assert.deepEqual(dm.dependencies, ["core >= 1.0"]);
    assert.deepEqual(dm.conflicts, ["alt.zaehler"]);
    assert.equal(dm.updateDiff.hasChanges, true);
    assert.deepEqual(dm.updateDiff.added, ["fs.stat"]);
    assert.equal(dm.technical.id, "trinity.ordner-zaehler");
    assert.equal(dm.technical.sha256, "deadbeef");
    assert.equal(dm.technical.sizeBytes, 4096);
  });

  it("formatModuleResult kennzeichnet Modulergebnisse strikt als untrusted Klartext", () => {
    const out = MV.formatModuleResult({
      id: "trinity.ordner-zaehler",
      ok: true,
      result: { count: 2, html: "<script>alert(1)</script>" },
      notices: ["Nur Lesezugriff genutzt"],
    });
    assert.equal(out.untrusted, true);
    assert.equal(out.ok, true);
    assert.match(out.trustLabel, /Unvertrautes Modulergebnis/);
    assert.match(out.text, /"count": 2/);
    assert.deepEqual(out.notices, ["Nur Lesezugriff genutzt"]);
  });

  it("index.html und panel-extensions.js sind sicher und vollständig verdrahtet", () => {
    const html = read("renderer", "index.html");
    const panel = read("renderer", "panel-extensions.js");

    const mvIdx = html.indexOf('<script src="marketplace-view.js"></script>');
    const peIdx = html.indexOf('<script src="panel-extensions.js"></script>');
    assert.ok(mvIdx !== -1 && peIdx !== -1 && mvIdx < peIdx, "marketplace-view.js vor panel-extensions.js");

    assert.doesNotMatch(panel, /innerHTML|eval\(|document\.write/);
    for (const msg of ["marketplace_get", "marketplace_refresh", "marketplace_install", "module_run", "module_result", "marketplace_info"]) {
      assert.ok(panel.includes(msg), `${msg} fehlt in panel-extensions.js`);
    }
    assert.match(panel, /MV\.formatModuleResult\(modOut\)/);
  });
});
