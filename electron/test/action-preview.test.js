// Produktreife Schritt 5d (Zieldatei 46.6, PROTOTYP): gemeinsame Vorschau vor dem Start, Freigabe an den Plan-Hash.
const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const ActionPreview = require("../renderer/action-preview.js");

const read = (rel) => fs.readFileSync(path.join(__dirname, "..", rel), "utf8");
const html = read("renderer/index.html");
const panel = read("renderer/panel-workflows.js");
const source = read("renderer/action-preview.js");

function fakeDocument() {
  const make = (tag) => ({
    tagName: tag.toUpperCase(), className: "", textContent: "", children: [], attrs: {},
    appendChild(child) { this.children.push(child); return child; },
    setAttribute(k, v) { this.attrs[k] = String(v); },
  });
  return { createElement: make };
}

const texts = (node) => [node.textContent, ...node.children.flatMap(texts)].filter(Boolean);

describe("Action Preview (action-preview.js)", () => {
  it("zeigt Ziel, Schritte mit Markierung, Dateien, Dienste, Kosten und den Plan-Hash", () => {
    const box = ActionPreview.render(fakeDocument(), {
      goal: "Recherche-Bericht zu „Tee“ im Kontext Personal",
      steps: [{ text: "Im Web suchen", reversible: false }, { text: "Bericht speichern", reversible: true }],
      files: [{ path: "Workflows/2026-11-25-tee-….md", change: "neu (löschbar)" }],
      services: [{ name: "Wikipedia, DuckDuckGo", transfer: "die Suchanfrage „Tee“" }],
      data_rooms: ["Personal: C:/vault"], cost: "keine bekannten Kosten", uncertainties: ["Quellen ungeprüft."],
      plan_hash: "abcdef0123456789",
    });
    const all = texts(box);
    assert.equal(box.className, "action-preview");
    const steps = box.children.find((c) => c.className === "ap-steps");
    assert.equal(steps.children[0].className, "ap-step ap-irreversible");
    assert.deepEqual(texts(steps.children[0]), ["Im Web suchen", " — nicht umkehrbar"]);
    assert.equal(steps.children[1].className, "ap-step");
    for (const t of ["Workflows/2026-11-25-tee-….md · neu (löschbar)", "Wikipedia, DuckDuckGo · überträgt die Suchanfrage „Tee“",
      "Personal: C:/vault", "keine bekannten Kosten", "Quellen ungeprüft."]) assert.ok(all.includes(t), t);
    assert.ok(all.some((t) => t.startsWith("Plan abcdef0123456789")));
  });

  it("leere oder kaputte Vorschau zeigt nur einen Satz", () => {
    assert.deepEqual(texts(ActionPreview.render(fakeDocument(), null)), ["Vorschau nicht verfügbar."]);
  });

  it("nur textContent, eingebunden vor dem Workflow-Panel, Start nur mit dem Hash der gezeigten Vorschau", () => {
    const code = source.replace(/\/\/[^\n]*/g, "");
    assert.ok(!/innerHTML|insertAdjacentHTML|eval\s*\(/.test(code));
    assert.ok(html.indexOf('src="action-preview.js"') > 0 && html.indexOf('src="action-preview.js"') < html.indexOf('src="panel-workflows.js"'));
    assert.match(html, /\.action-preview\{/);
    assert.match(panel, /if \(previewRequired\) \{\s*\r?\n\s*ctx\.send\(\{ type: "workflow_preview", topic \}\);/);
    assert.match(panel, /previewRequired = data\.preview_required === true;/);
    assert.match(panel, /topic: plan\.topic, plan_hash: plan\.preview\.plan_hash \}/);
    assert.match(panel, /data\.type === "workflow_preview_info" && view/);
  });
});
