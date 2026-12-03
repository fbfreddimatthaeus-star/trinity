"use strict";

// Tests für den Setup-Wizard (Beta-Vorbereitung 1.2): reine Logik
// (setup-logic.js), Lesen/Schreiben von settings.json (settings-io.js),
// Key-Prüfung (anthropic-check.js) sowie statische Sicherheits-Checks für
// Fenster, IPC und Renderer — gleiches Muster wie die übrigen Electron-Tests.

const { describe, it, beforeEach, afterEach } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const ROOT = path.join(__dirname, "..");
const logic = require(path.join(ROOT, "setup-logic.js"));
const { checkAnthropicKey } = require(path.join(ROOT, "anthropic-check.js"));

const read = (...parts) => fs.readFileSync(path.join(ROOT, ...parts), "utf-8");

const FRESH = {
  anthropic: { api_key: "sk-ant-DEIN-KEY" },
  stt: { input_device: null },
  memory: { vault_path: "C:\\trinity-vault" },
  tts: { engine: "pyttsx3" },
  setup: { completed: false },
};
const nothingExists = { exists: () => false };
const everythingExists = { exists: () => true };

// ---------------------------------------------------------------------------
describe("Wizard-Trigger: nur einmal, nur was noch fehlt (Reihenfolge nach Anhang D.4)", () => {
  // alles schon selbst festgelegt
  const DONE = {
    anthropic: { api_key: "sk-ant-api03-echterkey123" },
    stt: { input_device: "Mikrofon (Headset)" },
    memory: { vault_path: "C:\\trinity-vault" },
    tts: { engine: "xtts" },
    appearance: { preset: "titanium" },
    setup: { operating_mode: "local", age_confirmed: true,
      behavior: { address: "du", tone: "locker", length: "kurz", humor: true, name: "" } },
  };

  it("frische Installation zeigt Willkommen, Hardware, Verhalten, Aussehen, Mikrofon, Stimme, Schlüssel, Berechtigungen (Wallet zurückgestellt)", () => {
    assert.equal(logic.wizardNeeded(FRESH, nothingExists), true);
    assert.deepEqual(logic.stepsNeeded(FRESH, nothingExists),
      ["welcome", "hardware", "behavior", "appearance", "microphone", "tts", "api_key", "permissions"]);
  });

  it("das Wallet (Zieldatei 4.6) ist zurückgestellt: nie angeboten, nur als einzelner Schritt, öffnet den Assistenten nie allein", () => {
    assert.deepEqual(logic.DEFERRED_STEPS, ["wallet"]);
    assert.ok(!logic.stepsForMode({ setup: { completed: true } }, "all").includes("wallet"));
    assert.deepEqual(logic.stepsForMode({ setup: { completed: true } }, "wallet"), ["wallet"]);   // Code bleibt
    assert.deepEqual(logic.stepsNeeded({ ...DONE, setup: { ...DONE.setup, age_confirmed: false } }), ["welcome"]);
    assert.ok(!logic.stepsNeeded({ ...FRESH, setup: { ...FRESH.setup, wallet_seen: true } }, nothingExists).includes("wallet"));
    const done = { setup: { age_confirmed: true, operating_mode: "local", behavior: { address: "du", tone: "locker", length: "kurz", humor: true } },
      appearance: { preset: "titanium" }, stt: { input_device: "Mikro" }, tts: { engine: "xtts" },
      api_providers: { groq: { api_key: "@keystore" } } };
    assert.deepEqual(logic.stepsNeeded(done, nothingExists), []);                       // nur Wallet offen: kein Assistent
    const { patch } = logic.buildPatch({ wallet: { enabled: true }, ageConfirmed: true });
    assert.equal(patch.setup.wallet_seen, true);
    assert.deepEqual(patch.wallet, { enabled: true });
    assert.equal(logic.buildPatch({ wallet: { enabled: true } }).patch.wallet, undefined);   // ohne 18+ nicht an
    assert.equal(logic.buildPatch({ wallet: { enabled: false }, ageConfirmed: true }).patch.wallet, undefined);
  });

  it("der Gedächtnis-Ordner gehört nicht zum Erststart (D.4), „Einrichtung öffnen“ zeigt ihn weiter", () => {
    assert.ok(!logic.stepsNeeded(FRESH, nothingExists).includes("vault"));
    assert.ok(logic.stepsForMode(DONE, "all").includes("vault"));
  });

  it("setup.completed=true unterdrückt den Wizard immer — auch mit Platzhalter-Key (Nutzer-Instanz)", () => {
    const settings = { ...FRESH, setup: { completed: true } };
    assert.equal(logic.wizardNeeded(settings, nothingExists), false);
  });

  it("bereits gesetzte Felder werden übersprungen", () => {
    assert.deepEqual(logic.stepsNeeded(DONE), []);
    assert.equal(logic.wizardNeeded(DONE), false);
  });

  it("überspringt einzeln: bestätigtes Alter, gewähltes Verhalten und Aussehen, Key, Mikrofon", () => {
    const settings = { ...DONE, stt: { input_device: null }, tts: { engine: "pyttsx3" } };
    assert.deepEqual(logic.stepsNeeded(settings), ["microphone", "tts"]);
    assert.deepEqual(logic.stepsNeeded({ ...DONE, setup: { ...DONE.setup, age_confirmed: false } }), ["welcome"]);
    assert.deepEqual(logic.stepsNeeded({ ...DONE, appearance: {} }), ["appearance"]);
  });

  it("ein unvollständiges oder erfundenes Verhalten gilt nicht als gewählt", () => {
    for (const behavior of [{}, { address: "du" }, { address: "ihr", tone: "locker", length: "kurz", humor: true },
      { address: "du", tone: "locker", length: "kurz", humor: "ja" }]) {
      assert.deepEqual(logic.stepsNeeded({ ...DONE, setup: { ...DONE.setup, behavior } }), ["behavior"], JSON.stringify(behavior));
    }
  });

  it("leere/fehlende Settings brechen nichts (Regel 4/10)", () => {
    assert.doesNotThrow(() => logic.stepsNeeded({}, nothingExists));
    assert.doesNotThrow(() => logic.stepsNeeded(undefined, nothingExists));
    assert.equal(logic.wizardNeeded({}, nothingExists), true);
  });
});

describe("Modi: Ersteinrichtung, alles nochmal, einzelner Schritt", () => {
  it("'all' zeigt alle vier Schritte unabhängig vom Inhalt", () => {
    assert.deepEqual(logic.stepsForMode({ setup: { completed: true } }, "all"), logic.ALL_STEPS.filter((s) => s !== "wallet"));
  });
  it("ein einzelner Schritt (Link 'Setup öffnen' bei fehlendem Key) zeigt nur diesen", () => {
    assert.deepEqual(logic.stepsForMode(FRESH, "api_key"), ["api_key"]);
  });
  it("unbekannter Modus fällt auf 'nur fehlende Schritte' zurück", () => {
    assert.deepEqual(logic.stepsForMode(FRESH, "irgendwas", nothingExists), logic.stepsNeeded(FRESH, nothingExists));
  });
});

// ---------------------------------------------------------------------------
describe("API-Key: Platzhalter, Format, Vorbelegung", () => {
  it("erkennt Platzhalter wie das Backend (llm_service.is_placeholder_key)", () => {
    for (const key of [undefined, null, "", "   ", "sk-ant-DEIN-KEY"]) assert.equal(logic.isPlaceholderKey(key), true, String(key));
    assert.equal(logic.isPlaceholderKey("sk-ant-api03-abcdefghij"), false);
  });

  it("Formatprüfung: sk-ant- Präfix, mindestens 10 Zeichen danach, keine Leerzeichen", () => {
    assert.equal(logic.looksLikeAnthropicKey("sk-ant-api03-AbC_dEf-123456"), true);
    assert.equal(logic.looksLikeAnthropicKey("  sk-ant-api03-AbC_dEf-123456  "), true);
    for (const bad of ["", "sk-ant-", "sk-ant-kurz", "hallo", "sk-openai-abcdefghijklmn", "sk-ant-abc def ghijkl"]) {
      assert.equal(logic.looksLikeAnthropicKey(bad), false, bad);
    }
  });

  it("currentValues gibt NIE den gespeicherten Key an den Renderer", () => {
    const values = logic.currentValues({ anthropic: { api_key: "sk-ant-api03-GEHEIMGEHEIM" } });
    assert.equal(values.hasKey, true);
    assert.ok(!JSON.stringify(values).includes("GEHEIM"));
  });

  it("currentValues liefert sinnvolle Vorgaben (Standard-Vault, pyttsx3, Standard-Mikrofon, Du/locker, Titanium Copper)", () => {
    const values = logic.currentValues({});
    assert.deepEqual(values, {
      hasKey: false, providerKeys: { groq: false, gemini: false, openrouter: false }, operatingMode: "local",
      microphone: null, vaultPath: "C:\\trinity-vault", ttsEngine: "piper", ageConfirmed: false, ageGroup: null, juniorLocked: false, cloudConsent: false,
      cloudConsentText: "Ich bin einverstanden: Alles, was ich schreibe, geht an Groq. Gedächtnis-Inhalte bleiben auf "
        + "diesem PC, bekannte Namen werden durch Platzhalter ersetzt.",
      voice: { voiceDe: "", rate: "normal", pitch: "normal", voiceEn: "af_heart", piperVoice: "de_DE-kerstin-low" },
      behavior: { address: "du", tone: "locker", length: "kurz", humor: true, name: "" },
      appearance: { preset: "titanium", accent: "", font_scale: "normal", contrast: "normal", core_style: "particles" },
    });
  });
});

// ---------------------------------------------------------------------------
describe("Vault-Pfad-Validierung", () => {
  it("akzeptiert absolute Pfade und normalisiert (Slashes, Endbackslash)", () => {
    assert.deepEqual(logic.validateVaultPath("C:\\trinity-vault"), { ok: true, normalized: "C:\\trinity-vault" });
    assert.deepEqual(logic.validateVaultPath("D:/Daten/Trinity/"), { ok: true, normalized: "D:\\Daten\\Trinity" });
    assert.equal(logic.validateVaultPath("\\\\server\\freigabe\\trinity").ok, true);
    assert.equal(logic.validateVaultPath("  C:\\mit Leerzeichen\\vault  ").normalized, "C:\\mit Leerzeichen\\vault");
  });

  it("lehnt ab: leer, relativ, Laufwerks-Root, Systemordner, ungültige Zeichen, '..'", () => {
    for (const bad of ["", "   ", "vault", "relativ\\pfad", "C:", "C:\\", "C:\\Windows", "C:\\Windows\\System32\\x",
      "C:\\Program Files\\Trinity", 'C:\\vau"lt', "C:\\vault|x", "C:\\vault?", "C:\\a\\..\\b"]) {
      assert.equal(logic.validateVaultPath(bad).ok, false, `sollte abgelehnt werden: ${bad}`);
    }
  });

  it("jede Ablehnung hat eine verständliche deutsche Meldung", () => {
    const { error } = logic.validateVaultPath("relativ");
    assert.match(error, /vollständigen Pfad/);
  });

  it("checkVaultWritable legt den Ordner an und räumt die Testdatei wieder weg", () => {
    const base = fs.mkdtempSync(path.join(os.tmpdir(), "trinity-vault-"));
    const dir = path.join(base, "neu", "vault");
    try {
      assert.deepEqual(logic.checkVaultWritable(dir), { ok: true });
      assert.ok(fs.existsSync(dir));
      assert.deepEqual(fs.readdirSync(dir), []);
    } finally {
      fs.rmSync(base, { recursive: true, force: true });
    }
  });

  it("checkVaultWritable meldet verständlich, wenn nicht geschrieben werden kann", () => {
    const failing = { mkdirSync() { const e = new Error("no"); e.code = "EACCES"; throw e; } };
    const result = logic.checkVaultWritable("C:\\gesperrt", failing);
    assert.equal(result.ok, false);
    assert.match(result.error, /nicht speichern/);
  });
});

// ---------------------------------------------------------------------------
describe("buildPatch: Whitelist, Validierung, setup.completed", () => {
  it("baut den Patch aus allen vier Antworten und markiert die Einrichtung als abgeschlossen", () => {
    const { patch, ok, errors } = logic.buildPatch({
      apiKey: "sk-ant-api03-abcdefghij", microphone: "Mikrofon (Headset)", vaultPath: "C:\\trinity-vault", ttsEngine: "xtts",
    });
    assert.equal(ok, true);
    assert.deepEqual(errors, {});
    assert.deepEqual(patch, {
      anthropic: { api_key: "sk-ant-api03-abcdefghij" },
      stt: { input_device: "Mikrofon (Headset)" },
      memory: { vault_path: "C:\\trinity-vault" },
      tts: { engine: "xtts" },
      setup: { completed: true },
    });
  });

  it("leerer Key = übersprungen: der vorhandene Key wird NICHT angefasst", () => {
    const { patch } = logic.buildPatch({ apiKey: "", microphone: null, vaultPath: "C:\\v", ttsEngine: "pyttsx3" });
    assert.ok(!("anthropic" in patch));
    assert.equal(patch.stt.input_device, null); // Standard-Mikrofon ist eine gültige Antwort
  });

  it("Standard-Mikrofon (null/leer) wird als null gespeichert", () => {
    assert.equal(logic.buildPatch({ microphone: "" }).patch.stt.input_device, null);
    assert.equal(logic.buildPatch({ microphone: null }).patch.stt.input_device, null);
  });

  it("nur beantwortete Felder landen im Patch (einzelner Schritt lässt den Rest unberührt)", () => {
    const { patch } = logic.buildPatch({ apiKey: "sk-ant-api03-abcdefghij" }, { markCompleted: false });
    assert.deepEqual(patch, { anthropic: { api_key: "sk-ant-api03-abcdefghij" } });
  });

  it("ungültige Eingaben ergeben Fehler und KEINEN setup.completed-Marker", () => {
    const result = logic.buildPatch({ apiKey: "quatsch", vaultPath: "relativ", ttsEngine: "raketen-stimme" });
    assert.equal(result.ok, false);
    assert.deepEqual(Object.keys(result.errors).sort(), ["apiKey", "ttsEngine", "vaultPath"]);
    assert.ok(!("setup" in result.patch));
  });

  it("Whitelist: fremde Felder (z.B. self_dev, dashboard.auth) können den Wizard nie verlassen", () => {
    const { patch } = logic.buildPatch({
      apiKey: "", self_dev: { enabled: true }, dashboard: { auth: { enabled: false } },
      telegram: { bot_token: "x" }, __proto__: { polluted: true }, constructor: "x",
    });
    assert.deepEqual(Object.keys(patch), ["setup"]);
    assert.equal({}.polluted, undefined);
  });

  it("robust gegen null/undefined/Müll (Regel 4)", () => {
    assert.doesNotThrow(() => logic.buildPatch(null));
    assert.doesNotThrow(() => logic.buildPatch(undefined));
    assert.deepEqual(logic.buildPatch(undefined).patch, { setup: { completed: true } });
  });
});

// ---------------------------------------------------------------------------
describe("settings-io: sicher lesen und schreiben", () => {
  let dir;
  let previous;
  let io;

  beforeEach(() => {
    dir = fs.mkdtempSync(path.join(os.tmpdir(), "trinity-settings-"));
    previous = process.env.TRINITY_SETTINGS_PATH;
    process.env.TRINITY_SETTINGS_PATH = path.join(dir, "settings.json");
    delete require.cache[require.resolve(path.join(ROOT, "settings-io.js"))];
    io = require(path.join(ROOT, "settings-io.js"));
  });

  afterEach(() => {
    if (previous === undefined) delete process.env.TRINITY_SETTINGS_PATH;
    else process.env.TRINITY_SETTINGS_PATH = previous;
    fs.rmSync(dir, { recursive: true, force: true });
  });

  it("TRINITY_SETTINGS_PATH überschreibt den Pfad (Tests berühren nie die echte Config)", () => {
    assert.equal(io.settingsPath(), path.join(dir, "settings.json"));
  });

  it("settingsFileIsInvalid erkennt eine beschädigte Datei, aber nicht eine fehlende oder gültige", () => {
    assert.equal(io.settingsFileIsInvalid(), false); // keine Datei
    fs.writeFileSync(io.settingsPath(), '{ "a": 1, }');
    assert.equal(io.settingsFileIsInvalid(), true); // Komma zu viel
    fs.writeFileSync(io.settingsPath(), '["kein", "objekt"]');
    assert.equal(io.settingsFileIsInvalid(), true);
    fs.writeFileSync(io.settingsPath(), "");
    assert.equal(io.settingsFileIsInvalid(), true);
    fs.writeFileSync(io.settingsPath(), '{ "a": 1 }');
    assert.equal(io.settingsFileIsInvalid(), false);
    fs.writeFileSync(io.settingsPath(), "\ufeff" + '{ "a": 1 }');
    assert.equal(io.settingsFileIsInvalid(), false); // BOM (Notepad) ist erlaubt
  });

  it("main.js öffnet bei beschädigter settings.json den Wizard NICHT automatisch (--setup erzwingt ihn weiter)", () => {
    const main = fs.readFileSync(path.join(ROOT, "main.js"), "utf-8");
    assert.match(main, /const brokenSettings = settingsIO\.settingsFileIsInvalid\(\)/);
    assert.match(main, /forceSetup \|\| \(!brokenSettings && wizardNeeded\(loadSettings\(\)\)\)/);
  });

  it("ohne settings.json wird das Example gelesen", () => {
    const loaded = io.loadSettings();
    assert.equal(loaded.setup.completed, false);
    assert.equal(loaded.dashboard.host, "127.0.0.1");
  });

  it("updateSettings merged tief, erhält alle anderen Werte und legt ein .bak an", () => {
    fs.writeFileSync(io.settingsPath(), JSON.stringify({ tts: { engine: "pyttsx3", language: "de" }, eigenes: 42 }));
    io.updateSettings({ tts: { engine: "xtts" }, setup: { completed: true } });
    const saved = JSON.parse(fs.readFileSync(io.settingsPath(), "utf-8"));
    assert.deepEqual(saved, { tts: { engine: "xtts", language: "de" }, eigenes: 42, setup: { completed: true } });
    assert.equal(JSON.parse(fs.readFileSync(io.settingsPath() + ".bak", "utf-8")).tts.engine, "pyttsx3");
    assert.ok(!fs.existsSync(io.settingsPath() + ".tmp"), "Temp-Datei muss weg sein (atomares Schreiben)");
  });

  it("ohne settings.json entsteht die Datei aus dem EXAMPLE plus Patch, nie nur aus dem Patch", () => {
    io.updateSettings({ setup: { completed: true } });
    const saved = JSON.parse(fs.readFileSync(io.settingsPath(), "utf-8"));
    assert.equal(saved.setup.completed, true);
    assert.equal(saved.websocket.port, 8765);
    assert.ok(saved.local_llm && saved.memory);
  });

  it("überschreibt eine beschädigte settings.json NIE (sonst wären die Einstellungen des Nutzers weg)", () => {
    fs.writeFileSync(io.settingsPath(), "{ das ist kein json");
    assert.throws(() => io.updateSettings({ x: 1 }), io.SettingsError);
    assert.equal(fs.readFileSync(io.settingsPath(), "utf-8"), "{ das ist kein json");
  });

  it("die Fehlermeldung bei beschädigter Datei ist verständlich", () => {
    fs.writeFileSync(io.settingsPath(), "kaputt");
    assert.throws(() => io.updateSettings({}), /beschädigt/);
  });

  it("liest Dateien mit UTF-8-BOM (Notepad/PowerShell 5.1) korrekt", () => {
    fs.writeFileSync(io.settingsPath(), "\uFEFF" + JSON.stringify({ umlaut: "äöü" }));
    assert.equal(io.loadSettings().umlaut, "äöü");
  });

  it("deepMerge ersetzt Arrays und Skalare, verändert die Eingaben nicht", () => {
    const base = { a: { x: 1 }, list: [1, 2] };
    const merged = io.deepMerge(base, { a: { y: 2 }, list: [9] });
    assert.deepEqual(merged, { a: { x: 1, y: 2 }, list: [9] });
    assert.deepEqual(base, { a: { x: 1 }, list: [1, 2] });
  });
});

// ---------------------------------------------------------------------------
describe("Key-Check gegen Anthropic (Testfall 'Falscher API Key')", () => {
  const respond = (statusCode) => async () => ({ statusCode });

  it("200 -> gültig", async () => {
    assert.equal((await checkAnthropicKey("sk-ant-api03-abcdefghij", { request: respond(200) })).status, "valid");
  });

  it("401 und 403 -> ungültig, mit verständlicher Meldung", async () => {
    for (const code of [401, 403]) {
      const result = await checkAnthropicKey("sk-ant-api03-abcdefghij", { request: respond(code) });
      assert.equal(result.status, "invalid");
      assert.match(result.message, /nicht akzeptiert/);
    }
  });

  it("Server-/Rate-Limit-Fehler -> unbekannt (Nutzer entscheidet selbst)", async () => {
    for (const code of [429, 500, 503]) {
      assert.equal((await checkAnthropicKey("sk-ant-api03-abcdefghij", { request: respond(code) })).status, "unknown");
    }
  });

  it("Netzwerkfehler/Timeout -> unbekannt, nie eine Exception, keine rohe Fehlermeldung", async () => {
    const result = await checkAnthropicKey("sk-ant-api03-abcdefghij", {
      request: async () => { throw new Error("getaddrinfo ENOTFOUND api.anthropic.com"); },
    });
    assert.equal(result.status, "unknown");
    assert.ok(!/ENOTFOUND|getaddrinfo/.test(result.message));
  });

  it("leerer Key wird gar nicht erst gesendet", async () => {
    let called = false;
    const result = await checkAnthropicKey("   ", { request: async () => { called = true; return { statusCode: 200 }; } });
    assert.equal(result.status, "invalid");
    assert.equal(called, false);
  });

  it("sendet den Key als x-api-key an api.anthropic.com und sonst nirgends hin", () => {
    const src = read("anthropic-check.js");
    assert.match(src, /hostname:\s*API_HOST/);
    assert.match(src, /API_HOST\s*=\s*["']api\.anthropic\.com["']/);
    assert.match(src, /"x-api-key":\s*key/);
    assert.ok(!/console\.log\([^)]*key/i.test(src), "der Key darf nie geloggt werden");
  });
});

// ---------------------------------------------------------------------------
describe("Setup-Fenster: gehärtet (statische Prüfung)", () => {
  const src = read("setup-window.js");

  it("contextIsolation an, nodeIntegration aus, sandbox nicht abgeschaltet", () => {
    assert.match(src, /contextIsolation\s*:\s*true/);
    assert.match(src, /nodeIntegration\s*:\s*false/);
    assert.ok(!/sandbox\s*:\s*false/.test(src));
    assert.ok(!/webSecurity\s*:\s*false/.test(src));
  });

  it("jeder IPC-Handler prüft, dass der Aufruf aus dem Wizard-Fenster kommt", () => {
    const handlers = [...src.matchAll(/ipcMain\.(?:handle|on)\(\s*["'](setup-[a-z-]+)["']/g)].map((m) => m[1]);
    assert.deepEqual(handlers.sort(), [
      "setup-check-vault", "setup-finish", "setup-get-state", "setup-open-external", "setup-open-privacy",
      "setup-pick-vault-dir", "setup-save", "setup-test-key", "setup-validate-key",
    ]);
    assert.equal((src.match(/isFromWizard\(event\)/g) || []).length >= handlers.length, true);
  });

  it("externe Links nur über eine feste Allowlist (kein beliebiges shell.openExternal)", () => {
    assert.match(src, /EXTERNAL_ALLOWLIST/);
    assert.match(src, /EXTERNAL_ALLOWLIST\.some\(/);
    const { EXTERNAL_ALLOWLIST } = require(path.join(ROOT, "setup-window.js"));
    const allowed = (url) => EXTERNAL_ALLOWLIST.some((re) => re.test(url));
    assert.equal(allowed("https://console.anthropic.com/settings/keys"), true);
    for (const bad of ["http://console.anthropic.com/", "https://evil.example/", "file:///C:/Windows/notepad.exe",
      "https://console.anthropic.com.evil.example/", "javascript:alert(1)"]) {
      assert.equal(allowed(bad), false, bad);
    }
  });

  it("blockiert Navigation und neue Fenster", () => {
    assert.match(src, /setWindowOpenHandler\(\(\)\s*=>\s*\(\{\s*action:\s*["']deny["']/);
    assert.match(src, /will-navigate/);
  });

  it("schreibt settings.json nur über buildPatch-Whitelist + settings-io", () => {
    assert.match(src, /logic\.buildPatch\(answers/);
    assert.match(src, /settingsIO\.updateSettings\(patch\)/);
    assert.ok(!/writeFileSync/.test(src), "setup-window.js darf nicht selbst Dateien schreiben");
  });

  it("die Brücke im Preload exponiert nur die benötigten Funktionen, kein rohes ipcRenderer", () => {
    const preload = read("setup-preload.js");
    const exposed = [...preload.matchAll(/^\s{2}([a-zA-Z]+):\s*\(/gm)].map((m) => m[1]).sort();
    // B7 (2026-09-26): getWsToken liest nur den WebSocket-Token (Handler in main.js).
    // 2026-11-09 (Anhang D.4/D.6): Aussehen lesen, Datenschutzhinweis öffnen, Schlüssel testen
    assert.deepEqual(exposed, ["checkVault", "finish", "getAppearance", "getState", "getWsToken", "openExternal", "openPrivacy",
      "pickVaultDir", "save", "testKey", "validateKey"]);
    assert.ok(!/exposeInMainWorld\([^)]*ipcRenderer\s*\)/.test(preload));
  });
});

describe("Setup-Renderer: CSP und sichere DOM-Nutzung", () => {
  const html = read("renderer", "setup.html");
  const js = read("renderer", "setup.js");

  it("hat eine restriktive CSP ohne externe Quellen; Netzwerk nur zum lokalen Backend", () => {
    const csp = html.match(/http-equiv=["']Content-Security-Policy["'][^>]*content=(["'])((?:(?!\1)[\s\S])+)\1/i)[2];
    assert.match(csp, /default-src\s+'none'/);
    assert.match(csp, /script-src\s+'self'(;|$)/);
    assert.match(csp, /connect-src\s+ws:\/\/localhost:8765/);
    assert.ok(!/https?:\/\//.test(csp), "keine externen Hosts in der CSP");
    assert.ok(!/<script[^>]+src=["']https?:/i.test(html), "keine externen Skripte");
  });

  it("nutzt nirgends innerHTML/eval/document.write", () => {
    assert.ok(!/\.innerHTML\s*=/.test(js));
    assert.ok(!/\beval\s*\(/.test(js));
    assert.ok(!/new\s+Function\s*\(/.test(js));
    assert.ok(!/document\.write\s*\(/.test(js));
  });

  it("verbindet nur zu localhost", () => {
    assert.match(js, /WS_URL\s*=\s*["']ws:\/\/localhost:8765["']/);
  });

  it("der API-Key wird nie geloggt", () => {
    assert.ok(!/console\.(log|info|warn|error)\([^)]*(key|apiKey)/i.test(js));
  });

  it("Key-Schritt ist überspringbar ('Ohne Key fortfahren') und sagt klar, dass er optional ist", () => {
    assert.match(html, /Ohne Key fortfahren/);
    assert.match(html, /optional/);
  });

  it("nennt die vier Schritte aus dem Auftrag: Key, Mikrofon, Vault (Standard C:\\trinity-vault), Sprachausgabe", () => {
    for (const step of ["hardware", "api_key", "microphone", "vault", "tts"]) assert.match(html, new RegExp(`data-step="${step}"`));
    assert.equal(logic.DEFAULT_VAULT_PATH, "C:\\trinity-vault");
    assert.match(html, /Windows-Stimme/);
    assert.match(html, /XTTS/);
  });

  it("fordert nach dem Speichern einen Backend-Neustart an, damit Einstellungen wirken", () => {
    assert.match(js, /type:\s*["']restart_backend["']/);
    assert.match(js, /type:\s*["']get_setup_info["']/);
  });

  it("zeigt nach dem Neustart den Funktionstest (27.1 Punkt 10), ohne innerHTML und mit Rückfall auf Schließen", () => {
    assert.match(html, /<section id="check" hidden>/);
    assert.doesNotMatch(html, /class="step"[^>]*id="check"|id="check"[^>]*class="step"/);   // kein eigener Schritt
    assert.match(js, /type:\s*["']function_test["']/);
    assert.match(js, /data\.type === "function_test_result" && pendingCheck/);
    assert.match(js, /connects > before && isOpen\(\)/);      // erst das neu gestartete Backend fragen
    assert.match(js, /if \(!report \|\| report\.skipped\) return window\.setupAPI\.finish\(\)/);
    assert.match(js, /if \(checkShown\) return window\.setupAPI\.finish\(\)/);
    assert.doesNotMatch(js, /\.innerHTML\s*=/);
  });
});

describe("main.js: Wizard-Ablauf beim Start", () => {
  const main = read("main.js");

  it("zeigt den Wizard VOR dem HUD (wizardNeeded / --setup), dann erst createWindow()", () => {
    assert.match(main, /wizardNeeded\(loadSettings\(\)\)/);
    assert.match(main, /process\.argv\.includes\(["']--setup["']\)/);
    const wizardAt = main.indexOf("await setupWindow.open(");
    const windowAt = main.indexOf("createWindow();", wizardAt);
    assert.ok(wizardAt > 0 && windowAt > wizardAt, "createWindow() muss nach dem Wizard kommen");
  });

  it("Tray bietet 'Einrichtung öffnen…' und ist null-sicher, solange das HUD noch nicht existiert", () => {
    assert.match(main, /Einrichtung öffnen/);
    assert.match(main, /if \(!mainWindow\) return;/);
  });

  it("restart-backend, open-setup und die Panel-IPCs (2026-09-23) akzeptieren nur das Hauptfenster", () => {
    assert.match(main, /ipcMain\.handle\(\s*["']restart-backend["']/);
    assert.match(main, /ipcMain\.on\(\s*["']open-setup["']/);
    // Jeder privilegierte Handler prüft selbst, dass die Anfrage vom Hauptfenster kommt.
    for (const channel of ["restart-backend", "open-setup", "save-provider-settings", "copy-to-clipboard"]) {
      const start = main.search(new RegExp(`ipcMain\\.(?:handle|on)\\(\\s*["']${channel}["']`));
      assert.ok(start > 0, `Handler ${channel} fehlt`);
      const body = main.slice(start, main.indexOf("});", start));
      assert.match(body, /if \(!isFromMainWindow\(event\)/, `${channel} prüft das Hauptfenster nicht`);
    }
  });

  it("bleibt frei von Prozess-Import und Datei-Schreibzugriff (Logik liegt in eigenen Modulen)", () => {
    assert.ok(!/child_process/.test(main));
    assert.ok(!/writeFileSync/.test(main));
  });
});

// ---------------------------------------------------------------------------
// 2026-11-07 (Zieldatei 7.1 Kriterium 6): Hardware, Betriebsmodell, Schlüssel der Cloud-Anbieter
describe("Betriebsmodell und Cloud-Schlüssel", () => {
  it("ohne gewähltes Betriebsmodell kommt der Hardware-Schritt; ein gewähltes überspringt ihn", () => {
    assert.ok(logic.stepsNeeded(FRESH, nothingExists).includes("hardware"));
    assert.ok(!logic.stepsNeeded({ ...FRESH, setup: { operating_mode: "mixed" } }, nothingExists).includes("hardware"));
  });

  it("ein geschützter Schlüssel (@keystore) zählt als gesetzt — der Wert erreicht den Renderer nie", () => {
    const settings = { api_providers: { groq: { api_key: "@keystore" } } };
    assert.equal(logic.hasAnyCloudKey(settings), true);
    assert.deepEqual(logic.currentValues(settings).providerKeys, { groq: true, gemini: false, openrouter: false });
    assert.ok(!logic.stepsNeeded(settings, nothingExists).includes("api_key"));
  });

  it("Lokal schaltet jeden Cloud-Anbieter und die Spezialisten aus (Zieldatei 1.1)", () => {
    const settings = { api_providers: { groq: { api_key: "@keystore", enabled: true } } };
    const { patch, ok } = logic.buildPatch({ operatingMode: "local" }, { settings });
    assert.ok(ok);
    assert.equal(patch.routing_mode, "local_first");
    assert.equal(patch.specialists.enabled, false);
    assert.equal(patch.api_providers.groq.enabled, false);
    assert.equal(patch.api_providers.openai.enabled, false);
    assert.equal(patch.setup.operating_mode, "local");
    assert.equal(patch.setup.completed, true);
  });

  it("Gemischt schaltet nur Anbieter mit Schlüssel ein — neue und schon gespeicherte", () => {
    const settings = { api_providers: { gemini: { api_key: "@keystore" } } };
    const { patch, ok } = logic.buildPatch({ operatingMode: "mixed", keys: { groq: "gsk_abcdefghijkl" } }, { settings });
    assert.ok(ok);
    assert.equal(patch.routing_mode, "hybrid");
    assert.deepEqual(patch.api_providers.groq, { api_key: "gsk_abcdefghijkl", enabled: true });
    assert.deepEqual(patch.api_providers.gemini, { enabled: true });
    assert.equal(patch.api_providers.openai, undefined);
  });

  it("nur Schlüssel nachgetragen: im Gemischt-Betrieb ist der neue Anbieter gleich an", () => {
    const { patch } = logic.buildPatch({ keys: { openrouter: "sk-or-v1-abcdefghij" } },
      { settings: { setup: { operating_mode: "mixed" } } });
    assert.deepEqual(patch.api_providers.openrouter, { api_key: "sk-or-v1-abcdefghij", enabled: true });
  });

  it("Cloudbasiert nur mit Zustimmung, die den Anbieter aus der Schleuse nennt (Anhang D.2)", () => {
    const without = logic.buildPatch({ operatingMode: "cloud" });
    assert.equal(without.ok, false);
    assert.match(without.errors.operatingMode, /Cloudbasiert/);
    const settings = { data_gate: { conversation_providers: ["groq", "openrouter"] } };
    const { patch, ok } = logic.buildPatch({ operatingMode: "cloud", cloudConsent: true }, { settings });
    assert.ok(ok);
    assert.equal(patch.routing_mode, "cloud_first");
    assert.match(patch.setup.cloud_consent.text, /geht an Groq, OpenRouter\. Gedächtnis-Inhalte bleiben/);
    assert.match(patch.setup.cloud_consent.date, /^\d{4}-\d{2}-\d{2}$/);
    // ein anderes Betriebsmodell nimmt die Zustimmung zurück
    assert.equal(logic.buildPatch({ operatingMode: "mixed", cloudConsent: true }).patch.setup.cloud_consent, null);
    assert.match(logic.cloudConsentText({ data_gate: { allow_conversation: true, conversation_memory: true } }),
      /jeden eingeschalteten Cloud-Anbieter\. Auch Gedächtnis-Inhalte gehen mit\./);
    assert.equal(logic.currentValues({ setup: { cloud_consent: { text: "x", date: "2026-11-10" } } }).cloudConsent, true);
  });

  it("der Hardware-Schritt verlangt den Haken für Cloudbasiert, der Text kommt aus der Logik", () => {
    const html = read("renderer", "setup.html");
    const js = read("renderer", "setup.js");
    assert.match(html, /<label class="choice" id="cloud-consent-row" hidden>/);
    assert.match(html, /\.choice\[hidden\] \{ display: none; \}/);
    assert.match(js, /mode === "cloud" && !\$\("cloud-consent"\)\.checked/);
    assert.match(js, /\$\("cloud-consent-text"\)\.textContent = state\.values\.cloudConsentText/);
    assert.match(js, /errors\.operatingMode \? "hardware"/);
  });

  it("kaputte Schlüssel und unbekannte Betriebsmodelle werden abgelehnt", () => {
    assert.equal(logic.buildPatch({ keys: { groq: "gsk mit leerzeichen" } }).ok, false);
    assert.equal(logic.buildPatch({ keys: { groq: "kurz" } }).ok, false);
    assert.equal(logic.buildPatch({ operatingMode: "turbo" }).ok, false);
  });

  it("der Hardware-Schritt: Lokal vorgewählt, Laden nur auf Knopfdruck, alles per textContent", () => {
    const html = read("renderer", "setup.html");
    const js = read("renderer", "setup.js");
    assert.match(html, /<input type="radio" name="opmode" value="local" checked \/>/);
    assert.match(js, /type: "hardware_get"/);
    assert.match(js, /type: "model_pull", model: name/);
    assert.match(js, /startPull\(model\.name, status\)/);
    assert.match(js, /button\.addEventListener\("click"/);
    assert.ok(!/\.innerHTML\s*=/.test(js));
    assert.match(read("setup-window.js"), /settings: settingsIO\.loadSettings\(\)/);
  });

  it("der Hardware-Schritt: jedes Ollama-Modell laden und Rollen zuweisen (2026-11-17)", () => {
    const html = read("renderer", "setup.html");
    const js = read("renderer", "setup.js");
    assert.match(html, /<details id="hw-more">/);
    assert.match(html, /<input type="text" id="hw-free-name" maxlength="100"/);
    assert.match(html, /<div id="hw-roles"><\/div>/);
    assert.match(js, /\(info\.catalog \|\| \[\]\)\.filter\(\(m\) => !recommended\.has\(m\.name\) && !m\.installed\)/);
    assert.match(js, /\$\("hw-free-pull"\)\.addEventListener\("click", pullFreeName\)/);
    assert.match(js, /ws\.send\(JSON\.stringify\(\{ type: "model_assign", role, model: select\.value \}\)\)/);
    assert.match(js, /else if \(data\.type === "model_assigned"\) applyAssigned\(data\)/);
    // nach einem Download und nach dem Zuweisen neu laden, damit Rollen und Liste stimmen
    assert.equal((js.match(/ws\.send\(JSON\.stringify\(\{ type: "hardware_get" \}\)\)/g) || []).length >= 3, true);
  });
});

describe("Betriebsmodell: Vorwahl folgt dem tatsächlichen Betrieb", () => {
  it("ohne gespeicherte Wahl: hybrid -> Gemischt, cloud_first -> Cloud, sonst Lokal", () => {
    assert.equal(logic.currentValues({ routing_mode: "hybrid" }).operatingMode, "mixed");
    assert.equal(logic.currentValues({ routing_mode: "cloud_first" }).operatingMode, "cloud");
    assert.equal(logic.currentValues({ routing_mode: "local_first" }).operatingMode, "local");
    assert.equal(logic.currentValues({ routing_mode: "hybrid", setup: { operating_mode: "local" } }).operatingMode, "local");
  });
});
