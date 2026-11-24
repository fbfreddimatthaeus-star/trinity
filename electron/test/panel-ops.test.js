"use strict";

// Operations Center (Produktreife Schritt 5a): reine Anzeige-Helfer aus renderer/panel-ops.js
const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const V = require(path.join(__dirname, "..", "renderer", "panel-ops.js"));

describe("Operations Center — Anzeige", () => {
  it("kennt genau die sieben Zustände aus 46.4, vier davon offen", () => {
    assert.deepEqual(V.STATES, ["Wartend", "Aktiv", "Freigabe erforderlich", "Blockiert", "Fehlgeschlagen", "Abgebrochen", "Abgeschlossen"]);
    assert.deepEqual(V.OPEN, V.STATES.slice(0, 4));
    assert.deepEqual(Object.keys(V.BADGE).sort(), [...V.STATES].sort());
    assert.equal(V.BADGE.Fehlgeschlagen, "err");
  });

  it("Kosten nur, wenn gemessen: sonst ein Strich, nie eine geschätzte Null", () => {
    assert.equal(V.costText({ tokens: 0, cost_usd: 0 }), "–");
    assert.equal(V.costText({}), "–");
    assert.equal(V.costText({ tokens: 1200, cost_usd: 0 }), "1.200 Tokens · kostenlos");
    assert.equal(V.costText({ tokens: 1200, cost_usd: 0.0021 }), "1.200 Tokens · 0,0021 $");
  });

  it("Dauer und Uhrzeit lesbar, Unbekanntes als Strich", () => {
    assert.equal(V.durationText(null), "–");
    assert.equal(V.durationText(42), "42 s");
    assert.equal(V.durationText(300), "5 min 0 s");
    assert.equal(V.durationText(6300), "1 h 45 min");
    assert.equal(V.timeText("2026-11-24T11:45:00"), "11:45");
    assert.equal(V.timeText(null), "–");
  });

  it("Knöpfe folgen den controls; Workflow-Abbruch geht an den Workflow, nicht an die Aufgabe", () => {
    const task = { kind: "task", task_id: "t1", controls: { pause: true, resume: false, cancel: true, retry: false } };
    assert.deepEqual(V.actions(task).map((a) => a.msg), [{ type: "task_pause", task_id: "t1" }, { type: "task_cancel", task_id: "t1" }]);
    const wf = { kind: "workflow", task_id: "t2", workflow_id: "w1", controls: { pause: false, resume: false, cancel: true, retry: true } };
    assert.deepEqual(V.actions(wf).map((a) => a.msg), [{ type: "workflow_cancel", id: "w1" }, { type: "task_retry", task_id: "t2" }]);
    assert.deepEqual(V.actions({ kind: "task", task_id: "x" }), []);
  });

  it("neu geholt wird nur bei einem Zustandswechsel, nicht bei jedem Fortschritt", () => {
    const a = V.signature({ type: "task_update", tasks: [{ task_id: "t1", status: "running", progress: 0.1 }] });
    const b = V.signature({ type: "task_update", tasks: [{ task_id: "t1", status: "running", progress: 0.9 }] });
    const c = V.signature({ type: "task_update", tasks: [{ task_id: "t1", status: "completed" }] });
    assert.equal(a, b);
    assert.notEqual(a, c);
    assert.notEqual(V.signature({ type: "workflows_info", items: [{ id: "w", status: "review", version: 2 }] }),
      V.signature({ type: "workflows_info", items: [{ id: "w", status: "review", version: 3 }] }));
  });

  it("zählt je Zustand, nur vorhandene", () => {
    assert.equal(V.counts([{ state: "Aktiv" }, { state: "Aktiv" }, { state: "Fehlgeschlagen" }]), "2 Aktiv · 1 Fehlgeschlagen");
    assert.equal(V.counts([]), "");
  });
});
