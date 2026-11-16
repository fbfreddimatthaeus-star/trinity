"use strict";

// Inbox (HUD Nocturne, 2026-11-16, Schritt H4): sammelt Offenes aus den WS-Nachrichten, hat keine eigenen
// Ja/Nein-Knöpfe und zeigt im Work-Kontext nur feste Mock-Einträge ohne Aktion.

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const ROOT = path.join(__dirname, "..");
const Inbox = require(path.join(ROOT, "renderer", "inbox.js"));
const read = (name) => fs.readFileSync(path.join(ROOT, "renderer", name), "utf-8");
const src = read("inbox.js");
const html = read("index.html");
const app = read("app.js");

function fakeDocument() {
  return {
    createElement(tag) {
      const set = new Set();
      return {
        tagName: tag.toUpperCase(), children: [], className: "", textContent: "", title: "", type: "", listeners: {},
        appendChild(child) { this.children.push(child); return child; },
        removeChild(child) { this.children = this.children.filter((c) => c !== child); },
        get firstChild() { return this.children[0] || null; },
        addEventListener(name, fn) { this.listeners[name] = fn; },
        click() { this.listeners.click && this.listeners.click(); },
        classList: { toggle(n, on) { if (on) set.add(n); else set.delete(n); }, contains: (n) => set.has(n) },
      };
    },
  };
}

function setup() {
  const doc = fakeDocument();
  const root = doc.createElement("div");
  const countEl = doc.createElement("span");
  const opened = [];
  const inbox = Inbox.create(root, { countEl, doc, onOpen: (open) => opened.push(open) });
  return { inbox, root, countEl, opened };
}
const rows = (root) => root.children.filter((c) => /ib-item/.test(c.className));
const texts = (n) => [n.textContent, ...n.children.flatMap(texts)].filter(Boolean);

const NOTICE = { type: "system_notice", code: "pay_1", level: "warning", text: "Zahlung 2,00 € an Quelle freigeben?",
  choices: [{ type: "payment_decide", id: "p1", approve: true }, { type: "payment_decide", id: "p1", approve: false }] };

describe("Inbox — Nachrichten zu Einträgen", () => {
  it("startet leer mit „Nichts offen.“ in der Gruppe Privat", () => {
    const { root, countEl } = setup();
    assert.deepEqual(texts(root), ["Privat", "Nichts offen."]);
    assert.equal(countEl.textContent, "");
  });

  it("Meldung mit Ja/Nein wird Freigabe, system_notice_clear entfernt sie; Meldungen ohne Rückfrage bleiben draußen", () => {
    const { inbox, root, countEl } = setup();
    inbox.onMessage({ type: "system_notice", code: "ollama_down", level: "error", text: "Ollama ist nicht erreichbar." });
    assert.equal(rows(root).length, 0);
    inbox.onMessage(NOTICE);
    assert.equal(rows(root).length, 1);
    assert.equal(rows(root)[0].tagName, "BUTTON");
    assert.deepEqual(texts(rows(root)[0]), ["Freigabe", NOTICE.text]);
    assert.equal(countEl.textContent, "1");
    assert.equal(countEl.classList.contains("hot"), true);
    inbox.onMessage(NOTICE); // dieselbe Meldung erneut: ersetzt, stapelt nicht
    assert.equal(rows(root).length, 1);
    inbox.onMessage({ type: "system_notice_clear", code: "pay_1" });
    assert.equal(rows(root).length, 0);
  });

  it("Ziel-Vorschlag wird Frage; goals_info gleicht die offenen Vorschläge ab", () => {
    const { inbox } = setup();
    inbox.onMessage({ type: "goal_proposal", id: "g1", title: "Vokabeln üben", goal_title: "Spanisch B1" });
    assert.deepEqual(inbox.items().map((i) => [i.id, i.kind]), [["goal:g1", "question"]]);
    inbox.onMessage({ type: "goals_info", goals: [{ title: "Spanisch B1", pending: null }, { title: "Laufen", pending: { id: "g2", title: "5 km" } }] });
    assert.deepEqual(inbox.items().map((i) => i.id), ["goal:g2"]);
    assert.deepEqual(inbox.items()[0].open, { panel: "goals" });
  });

  it("task_update: fehlgeschlagen = blockiert, pausiert = Aufgabe, laufende und fertige nicht", () => {
    const { inbox } = setup();
    inbox.onMessage({ type: "task_update", tasks: [
      { task_id: "a", status: "running", description: "Lernen" },
      { task_id: "b", status: "failed", description: "Recherche" },
      { task_id: "c", status: "paused", description: "Bericht" },
      { task_id: "d", status: "completed", description: "Alt" },
    ] });
    assert.deepEqual(inbox.items().map((i) => [i.id, i.kind, i.title]), [
      ["task:b", "blocker", "Fehlgeschlagen: Recherche"], ["task:c", "task", "Pausiert: Bericht"]]);
    inbox.onMessage({ type: "task_update", tasks: [] });
    assert.equal(inbox.items().length, 0);
  });

  it("dashboard_data: nur ein wartender Self-Dev-Vorschlag wird Freigabe", () => {
    const { inbox } = setup();
    inbox.onMessage({ type: "dashboard_data", relevant_now: [{ tag: "Self-Dev", title: "Vorschlag wartet", desc: "Antwortzeit kürzen" }] });
    assert.deepEqual(inbox.items().map((i) => [i.id, i.kind, i.open.sec]), [["selfdev:open", "approval", "selfdev"]]);
    inbox.onMessage({ type: "dashboard_data", relevant_now: [{ tag: "Self-Dev", title: "Vorschlag umgesetzt" }] });
    assert.equal(inbox.items().length, 0);
  });

  it("Klick öffnet den Ort der Entscheidung; remove() nimmt einen Eintrag heraus", () => {
    const { inbox, root, opened } = setup();
    inbox.onMessage(NOTICE);
    rows(root)[0].click();
    assert.deepEqual(opened, [{ notice: "pay_1" }]);
    inbox.remove("notice:pay_1");
    assert.equal(rows(root).length, 0);
  });

  it("unbekannte oder kaputte Nachrichten ändern nichts", () => {
    const { inbox } = setup();
    for (const bad of [null, "x", {}, { type: "message" }, { type: "goal_proposal" }, { type: "task_update", tasks: "x" }]) {
      inbox.onMessage(bad);
    }
    assert.equal(inbox.items().length, 0);
  });
});

describe("Inbox — Work-Kontext ist nur Vorschau", () => {
  it("Work zeigt nur die Mock-Liste ohne Knöpfe, Personal danach wieder die echten Einträge", () => {
    const { inbox, root, countEl } = setup();
    inbox.onMessage(NOTICE);
    inbox.setContext("work");
    assert.equal(texts(root)[0], "Work · Mock");
    assert.equal(rows(root).length, Inbox.WORK_MOCK.length);
    for (const r of rows(root)) {
      assert.equal(r.tagName, "DIV", "Mock-Einträge sind keine Knöpfe");
      assert.match(r.className, /mock/);
      assert.ok(texts(r).includes("Mock"));
    }
    assert.equal(countEl.classList.contains("hot"), false);
    inbox.setContext("personal");
    assert.deepEqual(texts(rows(root)[0]), ["Freigabe", NOTICE.text]);
  });

  it("Mock-Einträge enthalten keine Mail-Adressen oder Links", () => {
    for (const m of Inbox.WORK_MOCK) assert.doesNotMatch(m.title, /@|https?:/);
  });
});

describe("Inbox — keine eigene Entscheidung, keine Speicherung, Verdrahtung", () => {
  it("inbox.js sendet nichts, speichert nichts und kennt keine Entscheidungs-Nachrichten", () => {
    for (const bad of [/localStorage/, /WebSocket/, /\bsend\(/, /fetch\(/, /_decide"\s*,\s*id/, /goal_decide/, /approve:/]) {
      assert.doesNotMatch(src, bad, String(bad));
    }
  });

  it("index.html: Inbox ist der erste Abschnitt der rechten Leiste, Skript vor app.js", () => {
    const first = html.indexOf('class="rr-sec" data-sec="');
    assert.match(html.slice(first), /^class="rr-sec" data-sec="inbox">/);
    assert.match(html, /id="rr-inbox"/);
    assert.match(html, /id="rr-count-inbox"/);
    const pos = html.indexOf('<script src="inbox.js"></script>');
    assert.ok(pos > 0 && pos < html.indexOf('<script src="app.js"></script>'));
  });

  it("app.js: jede WS-Nachricht geht an die Inbox, der Kontext schaltet sie um, Ja/Nein nimmt die Freigabe heraus", () => {
    assert.match(app, /panels\?\.handleMessage\(data\);\r?\n\s*inbox\?\.onMessage\(data\);/);
    assert.match(app, /onChange: \(ctx\) => inbox\?\.setContext\(ctx\)/);
    assert.match(app, /if \(code\) inbox\?\.remove\(`notice:\$\{code\}`\)/);
    assert.ok(app.indexOf("const inbox = window.TrinityInbox?.create(") < app.indexOf("const contextBar = window.TrinityContext?.create("));
  });
});
