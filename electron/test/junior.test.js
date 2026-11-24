"use strict";

// Junior-Modus (Zieldatei 8.4, Kriterium 9, 2026-11-12): Altersgruppe im Setup, Eltern-PIN, Panel.
// Statische Analyse und reine Logik, keine laufende App. Ausführen: npm test im Ordner electron/

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const logic = require("../setup-logic");
const read = (file) => fs.readFileSync(path.join(__dirname, "..", file), "utf-8");

describe("Junior-Modus im Setup", () => {
  it("16–17: Junior-Modus an, Eltern-PIN freiwillig und nie im Klartext", () => {
    const plain = logic.buildPatch({ ageGroup: "16-17" }, { markCompleted: false }).patch;
    assert.deepEqual(plain.setup, { age_confirmed: false, age_group: "16-17", terms_version: logic.TERMS_VERSION });
    assert.deepEqual(plain.junior, { enabled: true });
    const withPin = logic.buildPatch({ ageGroup: "16-17", juniorPin: "4711" }, { markCompleted: false }).patch;
    assert.equal(withPin.junior.enabled, true);
    assert.match(withPin.junior.pin_hash, /^[0-9a-f]{64}$/);
    // Salt und Hash sind zufälliges Hex und dürfen „4711“ zufällig enthalten (~0,15 %), nur der Rest zählt
    assert.ok(!JSON.stringify(withPin).replace(/[0-9a-f]{32,}/g, "").includes("4711"));
    assert.ok(logic.buildPatch({ ageGroup: "16-17", juniorPin: "12" }).errors.ageConfirmed);
  });

  it("unter 16: nur mit Einwilligung und Eltern-PIN", () => {
    assert.match(logic.buildPatch({ ageGroup: "u16", juniorPin: "4711" }).errors.ageConfirmed, /Einwilligung eines Elternteils/);
    assert.match(logic.buildPatch({ ageGroup: "u16", parentConsent: true }).errors.ageConfirmed, /Eltern-PIN/);
    const { patch, ok } = logic.buildPatch({ ageGroup: "u16", parentConsent: true, juniorPin: "4711" }, { markCompleted: false });
    assert.ok(ok);
    assert.equal(patch.setup.parent_consent, true);
    assert.equal(patch.junior.enabled, true);
    assert.ok(logic.buildPatch({ ageGroup: "12" }).errors.ageConfirmed);
  });

  it("derselbe PIN-Hash wie im Backend (backend/tests/test_junior.py)", () => {
    assert.equal(logic.hashJuniorPin("1234", "00".repeat(16)).pin_hash,
      "d5fd5b66d8f899844a8456f49c33f5a7b78f840ae4a53abfba45a6f047cb6c51");
  });

  it("mit Eltern-PIN ändert die Einrichtung weder Alter noch Junior-Modus, und das Wallet bleibt aus", () => {
    const settings = { setup: { age_group: "16-17" }, junior: { enabled: true, pin_hash: "ab", pin_salt: "cd" } };
    const { patch } = logic.buildPatch({ ageConfirmed: true, ageGroup: "16-17", wallet: { enabled: true } },
      { markCompleted: false, settings });
    assert.equal(patch.junior, undefined);
    assert.equal(patch.wallet, undefined);
    assert.deepEqual(patch.setup, { wallet_seen: true });
    assert.equal(logic.currentValues(settings).juniorLocked, true);
    // ohne PIN: wer im selben Lauf „jünger als 18“ wählt, bekommt kein Wallet
    assert.equal(logic.buildPatch({ ageGroup: "16-17", wallet: { enabled: true } }).patch.wallet, undefined);
  });

  it("die Altersgruppe zählt als beantwortet — der Willkommen-Schritt kommt nicht wieder", () => {
    const done = { setup: { age_group: "16-17", operating_mode: "local", behavior: { address: "du", tone: "locker", length: "kurz", humor: true } },
      appearance: { preset: "titanium" }, stt: { input_device: "Mikro" }, tts: { engine: "xtts" },
      api_providers: { groq: { api_key: "gsk_echt1234567890" } } };
    assert.ok(!logic.stepsNeeded(done).includes("welcome"));
  });

  it("das Setup sagt offen: Selbstauskunft, was der Modus sperrt, was Eltern sehen", () => {
    const html = read("renderer/setup.html");
    assert.match(html, /id="age-junior"/);
    assert.match(html, /<option value="16-17">16 oder 17<\/option>\s*<option value="u16">unter 16<\/option>/);
    assert.match(html, /ohne Wallet, Entwicklermodus und Selbstentwicklung/);
    assert.match(html, /Eltern sehen dort nur Zahlen zur Nutzung, nie einzelne Gespräche/);
    const js = read("renderer/setup.js");
    assert.match(js, /if \(state\.values\.juniorLocked\) return true;/);
    assert.match(js, /Object\.assign\(answers, \{ ageGroup: group, juniorPin: pin, parentConsent: \$\("parent-consent"\)\.checked \}\);/);
  });
});

describe("Panel Junior-Modus", () => {
  const panel = read("renderer/panel-junior.js");

  it("ist aus Settings erreichbar und fragt das Backend — entschieden wird dort", () => {
    assert.match(read("renderer/panels.js"), /text: "Junior-Modus …", on: \{ click: \(\) => ctx\.openPanel\("junior"\) \}/);
    assert.match(panel, /P\.register\("junior", \{/);
    assert.match(panel, /messages: \["junior_info", "junior_result", "junior_parent", "profile_info", "profile_result", "profile_export"\]/);
    assert.match(panel, /ctx\.send\(\{ type: "junior_unlock", pin: pin\.value \}\)/);
    assert.match(panel, /type: "junior_set"/);
  });

  it("verspricht keine Überwachung: nur Zahlen, Eltern werden nicht informiert, Übersicht bleibt nicht offen", () => {
    assert.match(panel, /Eltern werden darüber nicht informiert/);
    assert.match(panel, /Das Alter ist eine Selbstauskunft/);
    assert.match(panel, /usage = null;                 \/\/ die Übersicht bleibt nie offen stehen/);
  });

  it("Profil (5g): Selbstauskunft vom Backend, nie „verifiziert“, Ändern/Löschen mit PIN, Export als eigene Datei", () => {
    assert.match(panel, /text: profile\.self_report/);
    assert.doesNotMatch(panel, /verifiziert/i);
    assert.match(panel, /ctx\.send\(\{ type: "profile_get" \}\)/);
    assert.match(panel, /ctx\.send\(withPin\(\{ type: "profile_set", birth_date: date\.value \}\)\)/);
    assert.match(panel, /window\.confirm\("Profil mit Geburtsdatum[^"]*"\)\) return;\s*ctx\.send\(withPin\(\{ type: "profile_delete" \}\)\)/);
    assert.match(panel, /Kein Modell und kein Agent sieht es, nur die Altersgruppe/);
    assert.match(panel, /link\.download = "trinity-profil\.json"/);
  });
});
