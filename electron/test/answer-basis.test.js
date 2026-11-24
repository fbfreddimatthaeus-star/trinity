// Produktreife Schritt 5c (Zieldatei 46.5, PROTOTYP): Ansicht „Grundlage“ unter einer Antwort.
const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const AnswerBasis = require("../renderer/answer-basis.js");

const read = (rel) => fs.readFileSync(path.join(__dirname, "..", rel), "utf8");
const app = read("renderer/app.js");
const html = read("renderer/index.html");
const source = read("renderer/answer-basis.js");

function fakeDocument() {
  const make = (tag) => ({
    tagName: tag.toUpperCase(), className: "", textContent: "", children: [], attrs: {},
    appendChild(child) { this.children.push(child); return child; },
    setAttribute(k, v) { this.attrs[k] = String(v); },
  });
  return { createElement: make };
}

function texts(node) {
  return [node.textContent, ...node.children.flatMap(texts)].filter(Boolean);
}

describe("Ansicht „Grundlage“ (answer-basis.js)", () => {
  it("zeigt Modell, Quellen, Hinweis und Kontextwechsel, versteckte Einträge ohne Text", () => {
    const box = AnswerBasis.render(fakeDocument(), {
      ok: true, at: "2026-11-24T10:11:12", model: "qwen2.5:7b · lokal", where: "lokal", intent: "chat",
      answer_context: "personal", answer_context_label: "Personal", context_label: "Work",
      items: [{ kind: "bestätigter Fakt", title: "Der Nutzer mag Tee.", origin: "remember", warning: "abgelaufen seit 2000-01-01" },
        { kind: "Fakt", title: "nicht angezeigt", detail: "als geheim markiert", hidden: true }],
      note: "", disclaimer: "Eine Modellbegründung ist kein Beleg.",
    });
    const all = texts(box);
    assert.equal(box.className, "msg-basis");
    assert.ok(all.includes("qwen2.5:7b · lokal · lokal · chat · 10:11:12"));
    assert.ok(all.some((t) => t.includes("Antwort entstand im Kontext Personal")));
    assert.ok(all.includes("Der Nutzer mag Tee.") && all.includes("abgelaufen seit 2000-01-01"));
    const list = box.children.find((c) => c.className === "msg-basis-list");
    assert.equal(list.children[1].className, "msg-basis-item hidden-item");
    assert.ok(all.includes("Eine Modellbegründung ist kein Beleg."));
  });

  it("Fehler und unbekannte Antworten zeigen nur die Meldung", () => {
    const box = AnswerBasis.render(fakeDocument(), { ok: false, message: "Zu dieser Antwort ist keine Grundlage mehr gespeichert." });
    assert.deepEqual(texts(box), ["Zu dieser Antwort ist keine Grundlage mehr gespeichert."]);
  });

  it("nur textContent, eingebunden im HUD, Knopf nur mit basis und Navigation nach Bereichen", () => {
    const code = source.replace(/\/\/[^\n]*/g, "");                     // Kommentare nennen innerHTML
    assert.ok(!/innerHTML|insertAdjacentHTML|eval\s*\(/.test(code));
    assert.match(html, /<script src="answer-basis\.js"><\/script>/);
    assert.match(html, /\.msg-basis-btn\{/);
    assert.match(app, /if \(!data\.basis \|\| typeof data\.turn_id !== "string"/);
    assert.match(app, /classList\.contains\("nav-v2"\)\) return;/);
    assert.match(app, /send\(\{ type: "provenance_get", turn_id: data\.turn_id \}\)/);
    assert.match(app, /if \(data\.type === "provenance_info"\) showBasis\(data\);/);
    assert.match(app, /renderFeedback\(el, data\);\s*\r?\n\s*renderBasis\(el, data\);/);
    // die turn_id kann auch nur der Grundlage gehören: Daumen nur mit `feedback`
    assert.match(app, /if \(!data\.feedback\) return;/);
  });
});
