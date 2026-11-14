"use strict";

// electron/provider-settings.js (2026-09-23, Aufgabe 2): nur Cloud-Provider-
// Felder und routing_mode dürfen über IPC nach settings.json — alles andere
// wird abgelehnt. Plus: das Schreiben selbst über settings-io.js (Sandbox).

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const { buildProviderPatch, PROVIDERS, ROUTING_MODES } = require("../provider-settings");

describe("provider-settings.js — buildProviderPatch", () => {
  it("kennt die sieben Provider aus dem Auftrag plus Gemini und drei Routing-Modi", () => {
    assert.deepEqual(new Set(PROVIDERS), new Set(["openai", "groq", "mistral", "perplexity", "anthropic", "cohere", "together_ai", "gemini", "openrouter"]));
    assert.equal(buildProviderPatch({ provider: "gemini", api_key: "AIza-abc", enabled: true }).ok, true);
    assert.deepEqual(ROUTING_MODES, ["local_first", "cloud_first", "hybrid"]);
  });

  it("baut einen Patch für Key + enabled + Modell", () => {
    const r = buildProviderPatch({ provider: "groq", api_key: "  gsk-abc123  ", enabled: true, default_model: "llama-3.3-70b-versatile" });
    assert.deepEqual(r, { ok: true, patch: { api_providers: { groq: { api_key: "gsk-abc123", enabled: true, default_model: "llama-3.3-70b-versatile" } } } });
  });

  it("leeres Key-Feld heißt: Key unverändert lassen", () => {
    const r = buildProviderPatch({ provider: "openai", api_key: "", enabled: false });
    assert.deepEqual(r.patch, { api_providers: { openai: { enabled: false } } });
  });

  it("remove_key setzt den Key ausdrücklich auf leer", () => {
    const r = buildProviderPatch({ provider: "mistral", remove_key: true, enabled: false });
    assert.deepEqual(r.patch, { api_providers: { mistral: { api_key: "", enabled: false } } });
  });

  it("routing_mode allein ist erlaubt, unbekannte Modi nicht", () => {
    assert.deepEqual(buildProviderPatch({ routing_mode: "hybrid" }).patch,
      { routing_mode: "hybrid", setup: { cloud_consent: null } });
    assert.equal(buildProviderPatch({ routing_mode: "yolo" }).ok, false);
  });

  it("Cloud zuerst nur mit Zustimmung; ohne kommt der Text mit dem Anbieter zurück (Anhang D.2)", () => {
    const asked = buildProviderPatch({ routing_mode: "cloud_first" }, { data_gate: { conversation_providers: ["groq"] } });
    assert.equal(asked.ok, false);
    assert.equal(asked.needsConsent, true);
    assert.match(asked.consentText, /Alles, was ich schreibe, geht an Groq\./);
    const built = buildProviderPatch({ routing_mode: "cloud_first", cloud_consent: true });
    assert.ok(built.ok);
    assert.equal(built.patch.routing_mode, "cloud_first");
    assert.match(built.patch.setup.cloud_consent.text, /geht an Groq/);
    assert.equal(buildProviderPatch({ cloud_consent: true, provider: "groq", enabled: true }).patch.setup, undefined);
    const panel = fs.readFileSync(path.join(__dirname, "..", "renderer", "panel-models.js"), "utf8");
    assert.match(panel, /result\.needsConsent && window\.confirm\(/);
  });

  it("lehnt unbekannte Provider und fremde Felder ab (kein allgemeiner Schreibzugriff)", () => {
    assert.equal(buildProviderPatch({ provider: "evil", api_key: "x" }).ok, false);
    assert.equal(buildProviderPatch({ provider: "groq", anthropic: { api_key: "x" } }).ok, false);
    assert.equal(buildProviderPatch({ memory: { vault_path: "C:\\" } }).ok, false);
    assert.equal(buildProviderPatch(null).ok, false);
    assert.equal(buildProviderPatch([1, 2]).ok, false);
    assert.equal(buildProviderPatch({}).ok, false);
  });

  it("lehnt Keys mit Leer-/Steuerzeichen und zu lange Werte ab", () => {
    assert.equal(buildProviderPatch({ provider: "groq", api_key: "gsk abc" }).ok, false);
    assert.equal(buildProviderPatch({ provider: "groq", api_key: "gsk\nabc" }).ok, false);
    assert.equal(buildProviderPatch({ provider: "groq", api_key: "x".repeat(401) }).ok, false);
    assert.equal(buildProviderPatch({ provider: "groq", default_model: "m\u0000" }).ok, false);
    assert.equal(buildProviderPatch({ provider: "groq", enabled: "true" }).ok, false);
  });

  it("schreibt über settings-io.js nur den Patch und lässt alle anderen Werte stehen", () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "trinity-provider-"));
    const file = path.join(dir, "settings.json");
    fs.writeFileSync(file, JSON.stringify({ anthropic: { api_key: "sk-ant-bleibt" }, api_providers: { groq: { enabled: false, default_model: "alt" } } }));
    const previous = process.env.TRINITY_SETTINGS_PATH;
    process.env.TRINITY_SETTINGS_PATH = file;
    try {
      delete require.cache[require.resolve("../settings-io")];
      const settingsIO = require("../settings-io");
      settingsIO.updateSettings(buildProviderPatch({ provider: "groq", api_key: "gsk-neu", enabled: true }).patch);
      const saved = JSON.parse(fs.readFileSync(file, "utf-8"));
      assert.equal(saved.anthropic.api_key, "sk-ant-bleibt");
      assert.deepEqual(saved.api_providers.groq, { enabled: true, default_model: "alt", api_key: "gsk-neu" });
    } finally {
      if (previous === undefined) delete process.env.TRINITY_SETTINGS_PATH;
      else process.env.TRINITY_SETTINGS_PATH = previous;
      fs.rmSync(dir, { recursive: true, force: true });
    }
  });
});
