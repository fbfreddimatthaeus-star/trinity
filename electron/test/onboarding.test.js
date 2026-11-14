"use strict";

// Tests für die Begrüßung nach dem Setup (Beta-Vorbereitung 2.1) und den Knopf
// "Mikrofon kalibrieren" (2.2): Aufbau der Übersicht gegen ein winziges
// Fake-DOM (kein Browser nötig) + statische Prüfung der Verdrahtung in
// app.js/index.html, gleiches Muster wie connection-state.test.js.

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const ROOT = path.join(__dirname, "..");
const { build } = require(path.join(ROOT, "renderer", "onboarding-view.js"));
const viewSrc = fs.readFileSync(path.join(ROOT, "renderer", "onboarding-view.js"), "utf-8");
const appSrc = fs.readFileSync(path.join(ROOT, "renderer", "app.js"), "utf-8");
const htmlSrc = fs.readFileSync(path.join(ROOT, "renderer", "index.html"), "utf-8");

// Fake-DOM: nur was onboarding-view.js braucht. innerHTML wirft — wer es
// benutzt, fällt durch.
function fakeDoc() {
  return {
    createElement(tag) {
      const node = {
        tagName: tag, className: "", textContent: "", children: [], attrs: {},
        appendChild(child) { this.children.push(child); return child; },
        setAttribute(name, value) { this.attrs[name] = String(value); },
      };
      Object.defineProperty(node, "innerHTML", {
        set() { throw new Error("innerHTML ist verboten — textContent/createElement verwenden"); },
      });
      return node;
    },
  };
}

const byClass = (node, cls) => node.children.filter((c) => c.className.split(" ").includes(cls));

// So sendet das Backend die Übersicht (user_messages.capabilities()).
const PAYLOAD = {
  type: "onboarding",
  greeting:
    "Hey, ich bin Trinity. Du kannst mich mit Win+J aktivieren oder einfach sprechen wenn das Mikrofon aktiv ist.",
  capabilities: [
    { id: "voice", label: "Voice", active: true, detail: "aktiv" },
    { id: "builder", label: "Builder", active: true, detail: "aktiv (Win+B)" },
    { id: "dashboard", label: "Dashboard", active: false, detail: "deaktiviert" },
    { id: "vision", label: "Vision", active: false, detail: "LLaVA nicht installiert" },
  ],
  closing: "Sag mir einfach was du brauchst.",
};

describe("Begrüßung — Aufbau der Übersicht", () => {
  it("baut Begrüßung, vier Fähigkeiten und Schlusssatz in dieser Reihenfolge", () => {
    const bubble = build(fakeDoc(), PAYLOAD);
    assert.equal(bubble.className, "msg trinity onboarding");
    assert.deepEqual(bubble.children.map((c) => c.className), ["onb-greeting", "onb-caps", "onb-closing"]);
    assert.equal(bubble.children[0].textContent, PAYLOAD.greeting);
    assert.equal(bubble.children[2].textContent, "Sag mir einfach was du brauchst.");
  });

  it("zeigt je Fähigkeit Punkt, Name und Erklärung — grün nur wenn aktiv", () => {
    const list = build(fakeDoc(), PAYLOAD).children[1];
    assert.equal(list.tagName, "ul");
    assert.deepEqual(
      list.children.map((li) => li.className),
      ["onb-cap on", "onb-cap on", "onb-cap off", "onb-cap off"]
    );
    const vision = list.children[3];
    assert.deepEqual(vision.children.map((c) => c.className), ["onb-dot", "onb-label", "onb-detail"]);
    assert.equal(vision.children[1].textContent, "Vision");
    assert.equal(vision.children[2].textContent, "LLaVA nicht installiert");
  });

  it("der Punkt ist für Screenreader versteckt — der Zustand steht als Text im Detail", () => {
    const dot = build(fakeDoc(), PAYLOAD).children[1].children[0].children[0];
    assert.equal(dot.attrs["aria-hidden"], "true");
  });

  it("nur ein echtes `true` färbt den Punkt grün (kein 'false'-String, keine 1)", () => {
    for (const active of ["false", "true", 1, null, undefined]) {
      const bubble = build(fakeDoc(), { greeting: "Hi", capabilities: [{ label: "X", active }] });
      assert.equal(bubble.children[1].children[0].className, "onb-cap off", `active=${String(active)}`);
    }
  });
});

describe("Begrüßung — robust gegen unvollständige Daten", () => {
  it("ohne Begrüßungstext entsteht keine Bubble", () => {
    for (const data of [null, undefined, {}, { greeting: "" }, { greeting: "   " }, { greeting: 42 }, "text"]) {
      assert.equal(build(fakeDoc(), data), null, JSON.stringify(data));
    }
  });

  it("überspringt kaputte Einträge, zeigt die übrigen", () => {
    const bubble = build(fakeDoc(), {
      greeting: "Hi",
      capabilities: [null, {}, { label: "" }, { label: 5 }, { label: "Voice", active: true, detail: "aktiv" }],
    });
    const list = byClass(bubble, "onb-caps")[0];
    assert.equal(list.children.length, 1);
    assert.equal(list.children[0].children[1].textContent, "Voice");
  });

  it("ohne Fähigkeiten keine leere Liste, ohne Schlusssatz kein leerer Absatz", () => {
    for (const capabilities of [undefined, [], "kaputt", {}]) {
      const bubble = build(fakeDoc(), { greeting: "Hi", capabilities, closing: "  " });
      assert.deepEqual(bubble.children.map((c) => c.className), ["onb-greeting"]);
    }
  });

  it("lässt die Erklärung weg, wenn keine mitkommt (nur Punkt + Name)", () => {
    const li = build(fakeDoc(), { greeting: "Hi", capabilities: [{ label: "Voice", active: true }] }).children[1]
      .children[0];
    assert.deepEqual(li.children.map((c) => c.className), ["onb-dot", "onb-label"]);
  });

  it("gibt fremden Text unverändert als Text aus (kein HTML wird interpretiert)", () => {
    const hostile = '<img src=x onerror="alert(1)">';
    const bubble = build(fakeDoc(), {
      greeting: hostile,
      capabilities: [{ label: hostile, active: true, detail: hostile }],
      closing: hostile,
    });
    assert.equal(bubble.children[0].textContent, hostile);
    const li = bubble.children[1].children[0];
    assert.equal(li.children[1].textContent, hostile);
    assert.equal(li.children[2].textContent, hostile);
    assert.equal(bubble.children[2].textContent, hostile);
  });
});

describe("Begrüßung — statische Prüfung der Verdrahtung", () => {
  it("onboarding-view.js nutzt weder innerHTML noch eval", () => {
    assert.ok(!/\.innerHTML\s*=/.test(viewSrc));
    assert.ok(!/\beval\s*\(/.test(viewSrc));
    assert.ok(!/new\s+Function\s*\(/.test(viewSrc));
    assert.match(viewSrc, /\.textContent\s*=/);
  });

  it("index.html lädt onboarding-view.js VOR app.js", () => {
    const view = htmlSrc.indexOf('src="onboarding-view.js"');
    assert.ok(view > 0, "onboarding-view.js wird nicht geladen");
    assert.ok(view < htmlSrc.indexOf('src="app.js"'));
  });

  it("app.js reagiert auf den WS-Typ onboarding und baut die Bubble über onboarding-view.js", () => {
    assert.match(appSrc, /data\.type\s*===\s*["']onboarding["']/);
    assert.match(appSrc, /TrinityOnboarding\?\.build\(document,\s*data\)/);
  });

  it("eine zweite Begrüßung ersetzt die erste statt sich zu stapeln", () => {
    assert.match(appSrc, /querySelectorAll\(["']\.msg\.onboarding["']\)\.forEach\(\((\w+)\) => \1\.remove\(\)\)/);
  });

  it("die Punkte sind Kupfer (läuft) bzw. Titan (läuft nicht) — Titanium Copper, 2026-11-09", () => {
    assert.match(htmlSrc, /\.onb-cap\.on \.onb-dot\s*\{[^}]*#C68D61/);
    assert.match(htmlSrc, /\.onb-dot\s*\{[^}]*#716D66/);
  });
});

describe("Mikrofon kalibrieren — Knopf im HUD", () => {
  // Dashboard-Redesign (2026-09-22): der Knopf lebt jetzt in der
  // persistenten .top-bar statt im alten, absolut positionierten
  // #hud-links-Container — genau wie der Builder-Link (jetzt der
  // "Build"-Mode-Tab, gleiche ID #builder-link) bleibt er in BEIDEN
  // Modi sichtbar/klickbar (siehe .top-bar-Kommentar in index.html),
  // statt im Builder-Modus zu verschwinden.
  it("der Knopf existiert dauerhaft in der Top-Bar, neben dem Builder-Link", () => {
    const topBarStart = htmlSrc.indexOf('<div class="top-bar">');
    const contentAreaStart = htmlSrc.indexOf('<div class="content-area">');
    assert.ok(topBarStart > 0, ".top-bar fehlt");
    assert.ok(contentAreaStart > topBarStart, ".content-area sollte nach der Top-Bar folgen");
    const barHtml = htmlSrc.slice(topBarStart, contentAreaStart);
    assert.match(barHtml, /id="builder-link"/);
    assert.match(barHtml, /id="calibrate-btn"[^>]*>MIKROFON KALIBRIEREN</);
  });

  it("beide Knöpfe bleiben im Builder-Modus sichtbar (persistente Top-Bar, kein Verschwinden mehr)", () => {
    assert.match(htmlSrc, /\.top-bar\s*\{[^}]*position:\s*relative;\s*z-index:\s*3/);
    assert.ok(
      !/#panel\.builder-active #hud-links/.test(htmlSrc),
      "die alte hud-links-Ausblendregel sollte entfernt sein, die Top-Bar bleibt jetzt immer sichtbar"
    );
  });

  it("Builder-Link und Kalibrier-Knopf überlappen nicht: beide sind normale Flex-Kinder der Top-Bar, nicht absolut positioniert", () => {
    assert.ok(!/#hud-links/.test(htmlSrc), "#hud-links sollte nicht mehr existieren (siehe .top-bar)");
    assert.match(htmlSrc, /\.top-bar-left,\s*\.top-bar-right\s*\{[^}]*display:\s*flex/);
  });

  it("ein Klick sendet calibrate_mic ans Backend und sperrt den Knopf gegen Doppelklicks", () => {
    assert.match(appSrc, /calibrateBtn\.addEventListener\(["']click["']/);
    assert.match(appSrc, /send\(\{\s*type:\s*["']calibrate_mic["']\s*\}\)/);
    assert.match(appSrc, /calibrateBtn\.disabled\s*=\s*true/);
    assert.match(appSrc, /calibrateBtn\.disabled\s*=\s*false/);
  });

  it("ohne Verbindung passiert beim Klick nichts (kein Sperren ohne Messung)", () => {
    const handler = appSrc.match(/calibrateBtn\.addEventListener\([\s\S]*?\n {2}\}\);/);
    assert.ok(handler, "Klick-Handler nicht gefunden");
    const guard = handler[0].indexOf("readyState !== WebSocket.OPEN");
    assert.ok(guard > 0 && guard < handler[0].indexOf("calibrateBtn.disabled = true"));
  });

  it("der Hinweis-Knopf im Chat (wake_hint) nutzt denselben Nachrichtentyp", () => {
    assert.match(appSrc, /calibrate_mic:\s*\{[^}]*type:\s*["']calibrate_mic["']/);
  });
});

describe("2.4 — Builder-Link nur wenn das Feature an ist", () => {
  it("app.js blendet den Builder-Link bei builder.enabled=false aus, der Kalibrier-Knopf bleibt", () => {
    assert.match(appSrc, /if\s*\(!enabled\)\s*builderLink\.hidden\s*=\s*true/);
    assert.ok(!/calibrateBtn\.hidden\s*=\s*true/.test(appSrc));
  });
});
