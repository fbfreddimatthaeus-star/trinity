"use strict";

// Geschützter Schlüsselspeicher, Electron-Seite (2026-11-07, Zieldatei 4.4). Der Python-Helfer ist eine Attrappe —
// kein Test schreibt in die echte Windows-Anmeldeinformationsverwaltung.

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const { REF, SecretStoreError, protectSecrets, secretPathsInPatch } = require("../secret-store");

function recorder(result = true) {
  const calls = [];
  const run = (p, v) => {
    calls.push([p, v]);
    return result;
  };
  return { calls, run };
}

describe("secret-store — Schlüssel nie in settings.json", () => {
  it("ersetzt jeden Schlüssel im Patch durch den Verweis, nachdem der Helfer ihn gespeichert hat", () => {
    const { calls, run } = recorder();
    const patch = { api_providers: { groq: { api_key: "gsk_geheim", enabled: true } }, anthropic: { api_key: "sk-ant-x" } };
    const out = protectSecrets(patch, { run, sandbox: false });
    assert.equal(out.api_providers.groq.api_key, REF);
    assert.equal(out.api_providers.groq.enabled, true);
    assert.equal(out.anthropic.api_key, REF);
    assert.deepEqual(calls.sort(), [["anthropic.api_key", "sk-ant-x"], ["api_providers.groq.api_key", "gsk_geheim"]]);
    assert.equal(patch.api_providers.groq.api_key, "gsk_geheim", "Original bleibt unverändert");
  });

  it("ein entfernter Schlüssel löscht den Eintrag und bleibt leer", () => {
    const { calls, run } = recorder();
    const out = protectSecrets({ api_providers: { gemini: { api_key: "" } } }, { run, sandbox: false });
    assert.equal(out.api_providers.gemini.api_key, "");
    assert.deepEqual(calls, [["api_providers.gemini.api_key", ""]]);
  });

  it("scheitert der Helfer, wird nichts gespeichert (Fehler statt Klartext)", () => {
    const { run } = recorder(false);
    assert.throws(() => protectSecrets({ api_providers: { groq: { api_key: "gsk_x" } } }, { run, sandbox: false }), SecretStoreError);
  });

  it("Tests und Sandkästen (TRINITY_SETTINGS_PATH) fassen den echten Speicher nie an", () => {
    const { calls, run } = recorder();
    const out = protectSecrets({ api_providers: { groq: { api_key: "gsk_x" } } }, { run, sandbox: true });
    assert.equal(out.api_providers.groq.api_key, "gsk_x");
    assert.equal(calls.length, 0);
  });

  it("findet nur Schlüsselfelder, keine anderen Einstellungen", () => {
    assert.deepEqual(secretPathsInPatch({ routing_mode: "hybrid", api_providers: { groq: { enabled: true } } }), []);
    assert.deepEqual(secretPathsInPatch({ telegram: { bot_token: "1:AA" }, trinity_connect_master_token: "t" }),
      ["telegram.bot_token", "trinity_connect_master_token"]);
  });

  it("das Geheimnis geht über stdin an den Helfer, nie als Argument", () => {
    const src = fs.readFileSync(path.join(__dirname, "..", "secret-store.js"), "utf-8");
    assert.match(src, /\["-m", "backend\.services\.keystore", "set", secretPath\]/);
    assert.match(src, /input: value/);
  });

  it("settings-io schickt jeden Patch durch protectSecrets", () => {
    const src = fs.readFileSync(path.join(__dirname, "..", "settings-io.js"), "utf-8");
    assert.match(src, /safePatch = secretStore\.protectSecrets\(patch\)/);
    assert.match(src, /deepMerge\(loadForUpdate\(\), safePatch\)/);
  });
});
