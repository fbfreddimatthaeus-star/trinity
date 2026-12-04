"use strict";

// Inbox (HUD Nocturne, 2026-11-16, Schritt H4): sammelt Offenes aus den WS-Nachrichten und hat keine eigenen
// Ja/Nein-Knöpfe. Seit Vorschlag c tragen Workflows ihren Kontext; die Inbox zeigt nur den aktiven.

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

  it("zählt in mehrere Zähler zugleich (rechte Leiste und Topbar, Produktreife Schritt 2), fehlende werden übersprungen", () => {
    const doc = fakeDocument();
    const counters = [doc.createElement("span"), doc.createElement("span")];
    const inbox = Inbox.create(doc.createElement("div"), { countEl: [counters[0], null, counters[1]], doc });
    inbox.onMessage(NOTICE);
    for (const c of counters) {
      assert.equal(c.textContent, "1");
      assert.equal(c.classList.contains("hot"), true);
    }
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

describe("Inbox — Workflows je Kontext (Vorschlag c)", () => {
  const WF = {
    type: "workflows_info", context: "personal", items: [
      { id: "a1", context: "work", status: "review", title: "Marktüberblick", reason: "" },
      { id: "b2", context: "personal", status: "blocked", title: "Urlaub", reason: "Keine passende Quelle gefunden." },
      { id: "c3", context: "work", status: "in_progress", title: "läuft noch", reason: "" },
      { id: "d4", context: "work", status: "completed", title: "fertig", reason: "" },
    ],
  };

  it("review wird Freigabe, blocked wird Blockiert mit Grund; Laufendes und Fertiges bleibt draußen", () => {
    const { inbox } = setup();
    inbox.onMessage(WF);
    assert.deepEqual(inbox.items().map((i) => [i.id, i.kind, i.ctx, i.open.panel]),
      [["wf:a1", "approval", "work", "workflows"], ["wf:b2", "blocker", "personal", "workflows"]]);
    assert.equal(inbox.items()[1].title, "Blockiert: Urlaub — Keine passende Quelle gefunden.");
  });

  it("jeder Kontext zeigt nur seine Einträge, Kopf Privat bzw. Work", () => {
    const { inbox, root, countEl } = setup();
    inbox.onMessage(NOTICE);
    inbox.onMessage(WF);
    assert.equal(texts(root)[0], "Privat");
    assert.deepEqual(rows(root).map((r) => texts(r)[1]), [NOTICE.text, "Blockiert: Urlaub — Keine passende Quelle gefunden."]);
    inbox.setContext("work");
    assert.equal(texts(root)[0], "Work");
    assert.deepEqual(rows(root).map((r) => texts(r)[1]), ["Prüfen: Marktüberblick"]);
    assert.equal(countEl.textContent, "1");
    assert.equal(countEl.classList.contains("hot"), true);
  });

  it("eine neue Liste ersetzt die alten Workflow-Einträge", () => {
    const { inbox } = setup();
    inbox.onMessage(WF);
    inbox.onMessage({ type: "workflows_info", items: [] });
    assert.equal(inbox.items().length, 0);
  });

  it("die Hintergrund-Aufgabe eines Workflows erscheint nicht doppelt", () => {
    const { inbox } = setup();
    inbox.onMessage({ type: "task_update", tasks: [{ task_id: "t1", status: "paused", description: "Recherche-Bericht: x", workflow: "a1" }] });
    assert.equal(inbox.items().length, 0);
  });

  it("es gibt keine Mock-Liste mehr", () => {
    assert.equal(Inbox.WORK_MOCK, undefined);
    assert.doesNotMatch(src, /mock/i);
  });

  it("Self-Dev-Freigabe direkt in der Inbox mit Freigeben/Ablehnen-Aktionen (Stufe B)", () => {
    const doc = fakeDocument();
    const root = doc.createElement("div");
    const countEl = doc.createElement("span");
    const actions = [];
    const inbox = Inbox.create(root, { countEl, doc, onAction: (msg) => actions.push(msg) });
    inbox.onMessage({
      type: "selfdev_approval_pending",
      suggestion_id: "sd-42",
      title: "Timer-Fix",
      target_files: ["backend/main.py"],
    });
    assert.equal(inbox.items().length, 1);
    assert.equal(countEl.textContent, "1");
    const row = rows(root)[0];
    const btns = row.children.find((c) => c.className === "ib-actions").children;
    assert.equal(btns.length, 2);
    btns[0].listeners.click({ stopPropagation() {} });
    btns[1].listeners.click({ stopPropagation() {} });
    assert.deepEqual(actions, [
      { type: "selfdev_approve", suggestion_id: "sd-42" },
      { type: "selfdev_reject", suggestion_id: "sd-42" },
    ]);
    inbox.onMessage({ type: "selfdev_approval_resolved", suggestion_id: "sd-42" });
    assert.equal(inbox.items().length, 0);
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
