"use strict";

// Kontext-Leiste (HUD Nocturne, 2026-11-16, Schritt H3): Personal | Work. Work ist nur eine Vorschau mit Mock-Daten:
// startet immer als Personal, sperrt in Work die Eingabe, speichert nichts und schickt nichts ans Backend.

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const ROOT = path.join(__dirname, "..");
const Context = require(path.join(ROOT, "renderer", "context-bar.js"));
const read = (name) => fs.readFileSync(path.join(ROOT, "renderer", name), "utf-8");
const src = read("context-bar.js");
const html = read("index.html");
const app = read("app.js");

function node(extra = {}) {
  const set = new Set();
  return {
    attributes: {}, listeners: {}, dataset: {}, hidden: false, disabled: false, placeholder: "",
    setAttribute(name, value) { this.attributes[name] = String(value); },
    addEventListener(name, fn) { this.listeners[name] = fn; },
    click() { this.listeners.click && this.listeners.click(); },
    classList: { toggle(name, on) { if (on) set.add(name); else set.delete(name); }, contains: (name) => set.has(name) },
    ...extra,
  };
}

function setup() {
  const personal = node({ dataset: { ctx: "personal" } });
  const work = node({ dataset: { ctx: "work" } });
  const bar = { querySelectorAll: () => [personal, work] };
  const panel = node();
  const band = node({ hidden: true });
  const input = node({ placeholder: "Nachricht an Trinity" });
  const sendBtn = node();
  const seen = [];
  const ctl = Context.create({ bar, panel, band, input, sendBtn, onChange: (c) => seen.push(c) });
  return { ctl, personal, work, panel, band, input, sendBtn, seen };
}

describe("Kontext-Leiste — Verhalten", () => {
  it("startet als Personal, Eingabe offen, Band versteckt", () => {
    const { ctl, personal, work, panel, band, input, sendBtn } = setup();
    assert.equal(ctl.get(), "personal");
    assert.equal(personal.attributes["aria-pressed"], "true");
    assert.equal(work.attributes["aria-pressed"], "false");
    assert.equal(panel.classList.contains("ctx-work"), false);
    assert.equal(band.hidden, true);
    assert.equal(input.disabled, false);
    assert.equal(sendBtn.disabled, false);
  });

  it("Work sperrt Eingabe und Senden, zeigt das Band und markiert das Panel", () => {
    const { ctl, work, panel, band, input, sendBtn, seen } = setup();
    work.click();
    assert.equal(ctl.get(), "work");
    assert.equal(work.attributes["aria-pressed"], "true");
    assert.equal(panel.classList.contains("ctx-work"), true);
    assert.equal(band.hidden, false);
    assert.equal(input.disabled, true);
    assert.equal(input.placeholder, Context.LOCK_HINT);
    assert.equal(sendBtn.disabled, true);
    assert.deepEqual(seen, ["personal", "work"]);
  });

  it("zurück zu Personal stellt Platzhalter und Eingabe wieder her; toggle wechselt hin und her", () => {
    const { ctl, personal, input } = setup();
    ctl.toggle();
    assert.equal(ctl.get(), "work");
    personal.click();
    assert.equal(ctl.get(), "personal");
    assert.equal(input.disabled, false);
    assert.equal(input.placeholder, "Nachricht an Trinity");
    assert.equal(ctl.set("unsinn"), "personal", "unbekannte Werte fallen auf Personal zurück");
  });

  it("läuft ohne DOM-Teile (fehlende Elemente stürzen nicht ab)", () => {
    const ctl = Context.create({});
    assert.equal(ctl.toggle(), "work");
  });
});

describe("Kontext-Leiste — keine Speicherung, kein Backend", () => {
  it("context-bar.js speichert nichts und spricht nicht mit dem Backend", () => {
    for (const bad of [/localStorage/, /sessionStorage/, /WebSocket/, /\bsend\(/, /fetch\(/, /ipcRenderer/]) {
      assert.doesNotMatch(src, bad, String(bad));
    }
  });

  it("index.html: Leiste mit Personal aktiv und Work als Mock, Band versteckt, Skript vor app.js", () => {
    assert.match(html, /<div class="ctx-bar" id="ctx-bar" role="group" aria-label="Kontext">/);
    assert.match(html, /data-ctx="personal" aria-pressed="true">Personal</);
    assert.match(html, /data-ctx="work" aria-pressed="false"[^>]*>Work <span class="ctx-mock">Mock<\/span>/);
    assert.match(html, /<div class="ctx-band" id="ctx-band" role="status" hidden>/);
    const ctxPos = html.indexOf('<script src="context-bar.js"></script>');
    assert.ok(ctxPos > 0 && ctxPos < html.indexOf('<script src="app.js"></script>'));
  });

  it("app.js verdrahtet die Leiste mit Eingabe und Senden-Knopf", () => {
    assert.match(app, /window\.TrinityContext\?\.create\(\{/);
    assert.match(app, /input: textInput, sendBtn/);
  });
});
