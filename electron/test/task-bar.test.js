"use strict";

// Aufgaben-Leiste (2026-10-31, Presence Layer + Worker Layer): Formatierung in Node, das Bauen der Zeilen und der
// Details mit einem kleinen Schein-DOM, die Verdrahtung in app.js/index.html/display.* statisch.

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const ROOT = path.join(__dirname, "..");
const TaskBar = require(path.join(ROOT, "renderer", "task-bar.js"));
const Icons = require(path.join(ROOT, "renderer", "icons.js"));
const read = (name) => fs.readFileSync(path.join(ROOT, "renderer", name), "utf-8");
const taskBarSrc = read("task-bar.js");
const appSrc = read("app.js");
const htmlSrc = read("index.html");
const displaySrc = read("display.js");
const displayHtml = read("display.html");

const NOW = Date.parse("2026-10-31T10:00:00");
const LEARN = {
  task_id: "abc123", task_type: "learn", description: "Lernen: Quantencomputing", status: "running",
  progress: 0.8, current_step: "Unterthema 4 von 6: Quantenverschränkung", started_at: "2026-10-31T09:45:00",
  estimated_completion: "2026-10-31T10:12:00", cancellable: true, pausable: true,
  updates: [{ message: "Unterthema 3 von 6 fertig: Qubits", milestone: true, at: "2026-10-31T09:58:00" },
    { message: "Pausiert.", milestone: false, at: "2026-10-31T09:59:00" }],
};

// --- kleines Schein-DOM: genug für createElement/appendChild/textContent/Events ---
function fakeDocument() {
  const doc = {
    createElement(tag) {
      const node = {
        tagName: tag.toUpperCase(), children: [], className: "", textContent: "", style: {}, dataset: {},
        attributes: {}, hidden: false, listeners: {}, ownerDocument: doc, type: "", title: "",
        appendChild(child) { this.children.push(child); return child; },
        removeChild(child) { this.children = this.children.filter((c) => c !== child); },
        get firstChild() { return this.children[0] || null; },
        get childElementCount() { return this.children.length; },
        setAttribute(name, value) { this.attributes[name] = String(value); },
        addEventListener(name, fn) { this.listeners[name] = fn; },
        click() { this.listeners.click && this.listeners.click(); },
        classList: {
          set: new Set(),
          add(name) { this.set.add(name); },
          remove(name) { this.set.delete(name); },
          contains(name) { return this.set.has(name); },
        },
      };
      return node;
    },
    createElementNS(ns, tag) { return Object.assign(this.createElement(tag), { namespaceURI: ns }); },
  };
  return doc;
}

function texts(node) {
  return [node.textContent, ...node.children.flatMap(texts)].filter(Boolean);
}

describe("Aufgaben-Leiste — Formatierung", () => {
  it("Zeile wie im Auftrag: Aufgabe, Balken, Schritt, Restzeit (Text ohne Emoji, Produktreife Schritt 3)", () => {
    assert.equal(TaskBar.line(LEARN, NOW), "Lernen: Quantencomputing ████████░░ 4/6 · ~12 min");
  });

  it("Balken, Restzeit und Kurzform des Schritts", () => {
    assert.equal(TaskBar.bar(0), "░░░░░░░░░░");
    assert.equal(TaskBar.bar(1), "██████████");
    assert.equal(TaskBar.bar(0.67), "███████░░░");
    assert.equal(TaskBar.bar(null), null);                       // unbestimmt
    assert.equal(TaskBar.etaLabel("2026-10-31T10:00:30", NOW), "<1 min");
    assert.equal(TaskBar.etaLabel("2026-10-31T09:00:00", NOW), "");
    assert.equal(TaskBar.etaLabel(null, NOW), "");
    assert.equal(TaskBar.stepShort("Sub-Thema 3 of 6: x"), "3/6");
    assert.equal(TaskBar.stepShort("Suche Quellen (Wikipedia/DuckDuckGo)"), "Suche Quellen (Wikipedia/DuckDuckGo)");
  });

  it("pausiert, fertig, unbekannte Typen", () => {
    assert.equal(TaskBar.format({ ...LEARN, status: "paused" }, NOW).time, "pausiert");
    const done = TaskBar.format({ ...LEARN, status: "completed", progress: 1 }, NOW);
    assert.equal(done.time, "fertig");
    assert.equal(done.active, false);
    assert.equal(TaskBar.format({ task_type: "neu", description: "X" }, NOW).icon, "gear");
    assert.equal(TaskBar.format(LEARN, NOW).icon, "graduation-cap");
    assert.equal(TaskBar.format(null), null);
    assert.equal(TaskBar.line({ task_type: "codegen", description: "Code: Primzahl", progress: null,
      current_step: "Schreibe Code" }, NOW), "Code: Primzahl Schreibe Code");
  });
});

describe("Aufgaben-Leiste — Zeilen und Details", () => {
  it("baut je Aufgabe eine Zeile, blendet ein, Klick öffnet die Details", () => {
    const doc = fakeDocument();
    const bar = doc.createElement("div");
    bar.hidden = true;
    const opened = [];
    TaskBar.render(bar, [LEARN, { ...LEARN, task_id: "b", task_type: "research", description: "Recherche: Mond",
      progress: null }], { onOpen: (id) => opened.push(id) }, NOW);
    assert.equal(bar.hidden, false);
    assert.equal(bar.children.length, 2);
    assert.equal(bar.children[0].tagName, "BUTTON");
    assert.deepEqual(texts(bar.children[0]), ["Lernen: Quantencomputing", "4/6", "~12 min"]);
    const svg = bar.children[0].children[0].children[0];             // Phosphor-Icon statt Emoji (55.7)
    assert.equal(svg.tagName, "SVG");
    assert.equal(svg.attributes["aria-hidden"], "true");
    assert.equal(svg.children[0].attributes.d, Icons.PATHS["graduation-cap"]);
    assert.equal(bar.children[0].children[2].children[0].style.width, "80%");
    assert.match(bar.children[1].children[2].children[0].className, /indeterminate/);
    bar.children[1].click();
    assert.deepEqual(opened, ["b"]);
  });

  it("ohne Aufgaben ist die Leiste leer und blendet aus", () => {
    const doc = fakeDocument();
    const bar = doc.createElement("div");
    bar.classList.add("visible");
    TaskBar.render(bar, [], {}, NOW);
    assert.equal(bar.children.length, 0);
    assert.equal(bar.classList.contains("visible"), false);
  });

  it("Details: Meldungen (neueste oben), Fortschritt, Abbrechen und Pause", () => {
    const doc = fakeDocument();
    const panel = doc.createElement("section");
    const calls = [];
    TaskBar.renderDetails(panel, LEARN, {
      onCancel: (id) => calls.push(["cancel", id]), onPause: (id) => calls.push(["pause", id]),
      onClose: () => calls.push(["close"]),
    }, NOW);
    const all = texts(panel);
    assert.ok(all.includes("Lernen: Quantencomputing"));
    assert.ok(all.includes("läuft · 80 % · seit 09:45 · noch etwa 12 min"));
    assert.ok(all.includes("Unterthema 4 von 6: Quantenverschränkung"));
    const log = panel.children.find((c) => c.className === "td-updates");
    assert.deepEqual(log.children.map((li) => texts(li).join(" ")), ["09:59 Pausiert.", "09:58 Unterthema 3 von 6 fertig: Qubits"]);
    assert.match(log.children[1].className, /milestone/);
    const actions = panel.children.find((c) => c.className === "td-actions");
    assert.deepEqual(actions.children.map((b) => b.textContent), ["Pause", "Abbrechen"]);
    actions.children[0].click();
    actions.children[1].click();
    panel.children[0].children[1].click();
    assert.deepEqual(calls, [["pause", "abc123"], ["cancel", "abc123"], ["close"]]);
  });

  it("Details: Tokens und Kosten der Aufgabe in der Meta-Zeile (27.4), nichts ohne Modellaufruf", () => {
    const line = (task) => {
      const doc = fakeDocument();
      const panel = doc.createElement("section");
      TaskBar.renderDetails(panel, task, {}, NOW);
      return panel.children.find((c) => c.className === "td-meta").textContent;
    };
    assert.equal(line({ ...LEARN, tokens: 12345, cost_usd: 0.0123 }), "läuft · 80 % · seit 09:45 · noch etwa 12 min · 12.345 Tokens · 0,0123 $");
    assert.equal(line({ ...LEARN, tokens: 800, cost_usd: 0 }), "läuft · 80 % · seit 09:45 · noch etwa 12 min · 800 Tokens · kostenlos");
    assert.equal(line({ ...LEARN, tokens: 0, cost_usd: 0 }), "läuft · 80 % · seit 09:45 · noch etwa 12 min");
  });

  it("pausierte Aufgabe bietet Weiter; nicht abbrechbare keinen Abbrechen-Knopf", () => {
    const doc = fakeDocument();
    const panel = doc.createElement("section");
    TaskBar.renderDetails(panel, { ...LEARN, status: "paused", cancellable: false }, {}, NOW);
    const actions = panel.children.find((c) => c.className === "td-actions");
    assert.deepEqual(actions.children.map((b) => b.textContent), ["Weiter"]);
  });

  it("blockierte Aufgabe (Zieldatei 27.4): aktiv, ohne Restzeit, mit Grund, Abbrechen ja, Pause nein", () => {
    const task = { ...LEARN, status: "blocked", pausable: false, blocked_reason: "Rate-Limit von api.search.brave.com, warte 3 s" };
    const f = TaskBar.format(task, NOW);
    assert.equal(f.active, true);
    assert.equal(f.time, "blockiert");
    assert.match(TaskBar.line(task, NOW), /· blockiert$/);
    const doc = fakeDocument();
    const panel = doc.createElement("section");
    TaskBar.renderDetails(panel, task, {}, NOW);
    assert.equal(panel.children.find((c) => c.className === "td-meta").textContent, "blockiert · 80 % · seit 09:45");
    assert.equal(panel.children.find((c) => c.className === "td-step td-blocked").textContent,
      "Wartet: Rate-Limit von api.search.brave.com, warte 3 s");
    const actions = panel.children.find((c) => c.className === "td-actions");
    assert.deepEqual(actions.children.map((b) => b.textContent), ["Abbrechen"]);
  });

  it("Details: beteiligte Agenten und Modelle (Zieldatei 27.4), nichts ohne Angabe", () => {
    const agents = (task) => {
      const doc = fakeDocument();
      const panel = doc.createElement("section");
      TaskBar.renderDetails(panel, task, {}, NOW);
      const node = panel.children.find((c) => c.className === "td-step td-agents");
      return node ? node.textContent : null;
    };
    assert.equal(agents({ ...LEARN, agents: ["Trinity", "Lernen", "ollama/qwen2.5:7b"] }),
      "Beteiligt: Trinity, Lernen, ollama/qwen2.5:7b");
    assert.equal(agents({ ...LEARN, agents: [] }), null);
    assert.equal(agents({ ...LEARN, agents: [42, ""] }), null);
    assert.equal(agents(LEARN), null);
  });

  it("fehlgeschlagen (27.4): Versuch N von M, nächster Schritt, Wiederholen nur wenn erlaubt", () => {
    const failed = { ...LEARN, status: "failed", error: "Netz weg", attempt: 2, max_attempts: 2,
      next_step: "Du kannst sie im Aufgabenfeld wiederholen.", retryable: true };
    const doc = fakeDocument();
    const panel = doc.createElement("section");
    let retried = null;
    TaskBar.renderDetails(panel, failed, { onRetry: (id) => { retried = id; } }, NOW);
    assert.match(panel.children.find((c) => c.className === "td-meta").textContent, /Versuch 2 von 2/);
    assert.equal(panel.children.find((c) => c.className === "td-step td-next").textContent, failed.next_step);
    const actions = panel.children.find((c) => c.className === "td-actions");
    assert.deepEqual(actions.children.map((b) => b.textContent), ["Wiederholen"]);
    actions.children[0].click();
    assert.equal(retried, "abc123");
    const plain = doc.createElement("section");
    TaskBar.renderDetails(plain, { ...failed, retryable: false, max_attempts: 1 }, {}, NOW);
    assert.equal(plain.children.find((c) => c.className === "td-actions"), undefined);
    assert.doesNotMatch(plain.children.find((c) => c.className === "td-meta").textContent, /Versuch/);
  });

  it("Frage einer wartenden Aufgabe (27.4): Antwortfeld, Antworten schickt den Text, Entwurf bleibt beim Neuzeichnen", () => {
    const asking = { ...LEARN, status: "blocked", blocked_reason: "Frage: Welche Stadt?", question: "Welche Stadt?" };
    const doc = fakeDocument();
    const panel = doc.createElement("section");
    const sent = [];
    const handlers = { onAnswer: (id, text) => sent.push([id, text]) };
    TaskBar.renderDetails(panel, asking, handlers, NOW);
    const box = panel.children.find((c) => c.className === "td-question");
    assert.equal(box.children[0].textContent, "Welche Stadt?");
    const input = box.children[1];
    box.children[2].click();
    assert.deepEqual(sent, []);                       // leer: nichts senden
    input.value = "  Berlin ";
    TaskBar.renderDetails(panel, asking, handlers, NOW);   // Neuzeichnen alle 2 s
    const again = panel.children.find((c) => c.className === "td-question");
    assert.equal(again.children[1].value, "  Berlin ");
    again.children[2].click();
    assert.deepEqual(sent, [["abc123", "Berlin"]]);
    TaskBar.renderDetails(panel, { ...asking, question: "" }, handlers, NOW);
    assert.equal(panel.children.find((c) => c.className === "td-question"), undefined);
  });
});

describe("Aufgaben-Leiste — Verdrahtung und Sicherheit", () => {
  it("kein innerHTML, nur textContent", () => {
    assert.doesNotMatch(taskBarSrc, /\.(?:innerHTML|outerHTML)|insertAdjacentHTML/);
  });

  it("HUD: Leiste unter der Waveform, Skript vor app.js, task_update und die drei Steuerbefehle", () => {
    const bar = htmlSrc.indexOf('id="task-bar"');
    assert.ok(bar > htmlSrc.indexOf('id="hud-top"') && bar < htmlSrc.indexOf('class="core-wrap"'));
    assert.ok(htmlSrc.indexOf('src="task-bar.js"') < htmlSrc.indexOf('src="app.js"'));
    assert.match(htmlSrc, /<section id="task-details" role="dialog"/);
    assert.match(appSrc, /data\.type === "task_update"/);
    for (const type of ["task_cancel", "task_pause", "task_resume", "task_retry", "task_answer"]) {
      assert.match(appSrc, new RegExp(`type: "${type}"`));
    }
  });

  it("Display: Aufgaben in der Ecke unten rechts", () => {
    assert.match(displayHtml, /id="display-tasks"/);
    assert.ok(displayHtml.indexOf('src="task-bar.js"') < displayHtml.indexOf('src="display.js"'));
    assert.match(displaySrc, /data\.type === "task_update"/);
    assert.match(displaySrc, /TrinityTaskBar\.line\(task\)/);
  });
});
