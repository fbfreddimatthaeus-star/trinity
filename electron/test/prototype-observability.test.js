"use strict";

// Observability-Prototyp (Zieldatei v6.0 14.4, Schritt Z3, 2026-11-16): nur Mock-Daten, klar markiert,
// kein Netz, keine echten Adressen, jede Kennzahl mit Definition/Quelle/Zeitraum/Unsicherheit (21.1),
// keine Personen-Rankings (21.4). Liegt außerhalb von electron/, wird hier nur geprüft.

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const DIR = path.join(__dirname, "..", "..", "prototypes", "observability");
const read = (name) => fs.readFileSync(path.join(DIR, name), "utf-8");
const DATA = require(path.join(DIR, "mock-data.js"));
const PROTO = require(path.join(DIR, "proto.js"));
const PAGES = ["index.html", "private.html", "enterprise.html"];

function fakeDocument() {
  const byId = {};
  const doc = {
    title: "",
    createElement(tag) {
      const attrs = {};
      return {
        tagName: tag.toUpperCase(), children: [], className: "", textContent: "", style: {}, listeners: {},
        type: "", title: "", value: "", disabled: false,
        appendChild(child) { this.children.push(child); return child; },
        removeChild(child) { this.children = this.children.filter((c) => c !== child); },
        get firstChild() { return this.children[0] || null; },
        setAttribute(k, v) { attrs[k] = String(v); },
        getAttribute(k) { return k in attrs ? attrs[k] : null; },
        addEventListener(name, fn) { this.listeners[name] = fn; },
        fire(name) { this.listeners[name] && this.listeners[name](); },
        focus() { doc.focused = this; },
      };
    },
    getElementById: (id) => byId[id] || null,
    mount(id) { byId[id] = doc.createElement("div"); return byId[id]; },
  };
  return doc;
}

const all = (n) => [n, ...n.children.flatMap(all)];
const find = (n, pred) => all(n).filter(pred);
const text = (n) => all(n).map((c) => c.textContent).filter(Boolean).join(" ");

// alle Blöcke einer Ansicht, auch in Spalten und Abteilungs-Umschaltern
function blocksOf(blocks) {
  return blocks.flatMap((b) => [b,
    ...(b.blocks ? blocksOf(b.blocks) : []),
    ...(b.options ? b.options.flatMap((o) => blocksOf(o.blocks)) : [])]);
}
const allBlocks = (app) => Object.values(app.sections).flatMap((s) => blocksOf(s.blocks));

function bootAt(appKey, hash) {
  const doc = fakeDocument();
  const nav = doc.mount("nav");
  const main = doc.mount("main");
  const win = { location: { hash }, listeners: {}, addEventListener(n, fn) { this.listeners[n] = fn; } };
  PROTO.boot(doc, win, appKey, DATA);
  return { doc, nav, main, win };
}

describe("Prototyp — Seiten und Kennzeichnung", () => {
  it("jede Seite trägt das Mock-Band, ganz oben im body", () => {
    for (const page of PAGES) {
      const html = read(page);
      assert.match(html, /<body[^>]*>\s*<div class="mock-band" role="note">MOCK-DATEN — keine echten Werte/, page);
      assert.match(html, /<title>[^<]*\(Mock\)<\/title>/, page);
    }
  });

  it("Private hat die 8 Bereiche aus 21.2, Enterprise die 9 aus 21.3, in dieser Reihenfolge", () => {
    assert.deepEqual(Object.values(DATA.private.sections).map((s) => s.title), [
      "Übersicht", "Agenten", "Aufgaben", "Workflows", "Modelle & Verbrauch", "Verlauf & Traces", "Marktplatz", "Einstellungen"]);
    assert.deepEqual(Object.values(DATA.enterprise.sections).map((s) => s.title), [
      "Organisation", "Struktur", "Abteilungen", "Workflows", "Agenten & Registry", "Mitglieder & Verbindungen",
      "Richtlinien & Sicherheit", "Analyse & Kosten", "Audit"]);
  });

  it("die Seiten laden erst mock-data.js, dann proto.js, und sagen, welche Ansicht sie sind", () => {
    for (const app of ["private", "enterprise"]) {
      const html = read(`${app}.html`);
      assert.match(html, new RegExp(`<body data-app="${app}">`));
      assert.ok(html.indexOf('src="mock-data.js"') < html.indexOf('src="proto.js"'));
    }
  });
});

describe("Prototyp — Daten nach Zieldatei 21/22", () => {
  it("jede Kennzahl hat Definition, Quelle, Zeitraum und Unsicherheit (21.1)", () => {
    let n = 0;
    for (const app of [DATA.private, DATA.enterprise]) {
      for (const b of allBlocks(app).filter((x) => x.type === "metrics")) {
        for (const m of b.items) {
          n += 1;
          for (const k of ["label", "value", "def", "source", "period", "uncertainty"]) {
            assert.ok(String(m[k] || "").trim(), `${m.label}: ${k} fehlt`);
          }
          assert.match(m.source, /\(Mock\)/, `${m.label}: Quelle muss als Mock erkennbar sein`);
        }
      }
    }
    assert.ok(n >= 20, `nur ${n} Kennzahlen`);
  });

  it("keine Spalte bewertet Personen (21.4, 22.3)", () => {
    for (const b of allBlocks(DATA.enterprise).filter((x) => x.cols)) {
      for (const c of b.cols) assert.doesNotMatch(c, /rang|ranking|produktiv|aktivit|leistung|score/i, `${b.title}: ${c}`);
    }
  });

  it("Work-Inbox ist optisch getrennt und als Work markiert", () => {
    const work = allBlocks(DATA.private).filter((b) => b.tone === "work");
    assert.equal(work.length, 1);
    assert.match(work[0].title, /^Inbox · Work/);
  });

  it("Trace zeigt Inhalte nur redigiert, Export ist eine gesperrte Aktion (21.2)", () => {
    const trace = allBlocks(DATA.private).find((b) => b.type === "trace");
    assert.ok(trace.actions.includes("Trace exportieren"));
    const { main } = bootAt("private", "#traces");
    assert.equal(find(main, (n) => n.className === "redacted").length, trace.steps.length);
  });
});

describe("Prototyp — kein Netz, keine echten Daten", () => {
  const files = fs.readdirSync(DIR);

  it("keine http(s)-Adresse, Mail-Adressen nur @example.org", () => {
    for (const f of files) {
      const src = read(f);
      assert.doesNotMatch(src, /https?:\/\//i, f);
      for (const mail of src.match(/[\w.+-]+@[\w-]+(\.[\w-]+)+/g) || []) assert.match(mail, /@example\.org$/, `${f}: ${mail}`);
    }
  });

  it("Skripte senden, speichern und interpretieren nichts", () => {
    for (const f of ["proto.js", "mock-data.js"]) {
      const src = read(f);
      for (const bad of [/fetch\(/, /WebSocket/, /XMLHttpRequest/, /localStorage/, /sessionStorage/, /indexedDB/, /innerHTML/, /\beval\(/, /\brequire\(/]) {
        assert.doesNotMatch(src, bad, `${f}: ${bad}`);
      }
    }
  });

  it("CSP der Seiten verbietet Netzverbindungen", () => {
    for (const page of PAGES) assert.match(read(page), /connect-src 'none'/, page);
  });

  it("Prototyp liegt nicht im Dashboard-Ordner, der im WLAN ausgeliefert wird", () => {
    assert.equal(fs.existsSync(path.join(__dirname, "..", "..", "backend", "dashboard", "static", "observability")), false);
  });
});

describe("Prototyp — Darstellung (Fake-DOM)", () => {
  it("jeder Bereich beider Ansichten rendert, Navigation markiert den aktuellen", () => {
    for (const appKey of ["private", "enterprise"]) {
      const app = DATA[appKey];
      for (const [key, sec] of Object.entries(app.sections)) {
        const { doc, nav, main } = bootAt(appKey, `#${key}`);
        assert.equal(find(main, (n) => n.tagName === "H2")[0].textContent, sec.title);
        const current = find(nav, (n) => n.getAttribute && n.getAttribute("aria-current") === "page");
        assert.deepEqual(current.map((n) => n.getAttribute("href")), [`#${key}`]);
        assert.match(doc.title, /\(Mock\)$/);
      }
    }
  });

  it("unbekannter Hash zeigt den ersten Bereich; hashchange wechselt und setzt den Fokus auf main", () => {
    const { doc, main, win } = bootAt("private", "#gibtsnicht");
    assert.equal(find(main, (n) => n.tagName === "H2")[0].textContent, "Übersicht");
    win.location.hash = "#models";
    win.listeners.hashchange();
    assert.equal(find(main, (n) => n.tagName === "H2")[0].textContent, "Modelle & Verbrauch");
    assert.equal(doc.focused, main);
  });

  it("alle Aktions-Knöpfe sind gesperrt und sagen warum", () => {
    for (const appKey of ["private", "enterprise"]) {
      for (const key of Object.keys(DATA[appKey].sections)) {
        const { main } = bootAt(appKey, `#${key}`);
        const actionButtons = find(main, (n) => n.className === "actions").flatMap((a) => a.children.filter((c) => c.tagName === "BUTTON"));
        for (const b of actionButtons) {
          assert.equal(b.disabled, true, `${appKey}/${key}: ${b.textContent}`);
          assert.match(b.title, /Mock/);
        }
      }
    }
  });

  it("Abteilungs-Umschalter zeigt die gewählte Abteilung", () => {
    const { main } = bootAt("enterprise", "#departments");
    assert.match(text(main), /Abteilung Vertrieb/);
    const buchhaltung = find(main, (n) => n.tagName === "BUTTON" && n.textContent === "Buchhaltung")[0];
    buchhaltung.fire("click");
    assert.match(text(main), /Abteilung Buchhaltung/);
    assert.doesNotMatch(text(main), /Abteilung Vertrieb/);
    assert.equal(buchhaltung.getAttribute("aria-pressed"), "true");
  });

  it("Audit-Filter: filterRows und Auswahl im Formular", () => {
    const audit = allBlocks(DATA.enterprise).find((b) => b.type === "audit");
    assert.equal(PROTO.filterRows(audit.rows, audit.cols, { Agent: "", Benutzer: "" }).length, audit.rows.length);
    assert.equal(PROTO.filterRows(audit.rows, audit.cols, { Agent: "Extraktion" }).length, 1);

    const { main } = bootAt("enterprise", "#audit");
    const count = find(main, (n) => n.className === "count")[0];
    assert.equal(count.textContent, `${audit.rows.length} von ${audit.rows.length} Einträgen`);
    const selects = find(main, (n) => n.tagName === "SELECT");
    assert.equal(selects.length, audit.filters.length);
    const agent = selects[audit.filters.indexOf("Agent")];
    agent.value = "Extraktion";
    agent.fire("change");
    assert.equal(count.textContent, `1 von ${audit.rows.length} Einträgen`);
    const body = find(main, (n) => n.tagName === "TBODY")[0];
    assert.equal(body.children.length, 1);
  });
});
