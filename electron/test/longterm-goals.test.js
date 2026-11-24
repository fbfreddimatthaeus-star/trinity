"use strict";

// Oberfläche der Langzeit-Ziele (2026-09-25): Ziele-Panel (Goal Engine),
// Daumen hoch/runter unter Antworten (Lernsignal für den Fugu-Router), Abschnitt
// "Fugu · Jev · Colibri" im Models-Panel. Statische Quellcode-Prüfung wie
// panels.test.js; das echte Verhalten ist live per CDP geprüft (STATUS.md).

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const ROOT = path.join(__dirname, "..");
const read = (rel) => fs.readFileSync(path.join(ROOT, rel), "utf-8");
const html = read("renderer/index.html");
const app = read("renderer/app.js");
const goals = read("renderer/panel-goals.js");
const models = read("renderer/panel-models.js");
const backend = fs.readFileSync(path.join(ROOT, "..", "backend", "main.py"), "utf-8");

describe("Ziele-Panel", () => {
  it("Rail-Button 'Ziele' mit Punkt für offene Vorschläge", () => {
    assert.match(html, /<button class="rail-btn" type="button" data-panel="goals" aria-pressed="false" id="goals-btn"[^>]*>/);
    assert.match(html, /<span class="rail-dot" id="goals-pending-dot" hidden><\/span>/);
    assert.match(goals, /getElementById\("goals-pending-dot"\)/);
  });

  it("registriert das Panel und hört auch geschlossen auf Vorschläge", () => {
    assert.match(goals, /P\.register\("goals", \{/);
    assert.match(goals, /messages: \["goals_info", "goal_result", "goal_proposal"[,\]]/);
    assert.match(goals, /ctx\.appendToTranscript\(proposalCard\(ctx, data\)\)/);
  });

  it("deckt Anlegen, Teilziele, Aufgaben, Prüfen, Entscheiden und Status ab — jeweils mit Backend-Handler", () => {
    const sent = new Set([...goals.matchAll(/send\(\{ type: "([a-z_]+)"/g)].map((m) => m[1]));
    for (const type of ["goals_get", "goal_create", "goal_milestone", "goal_add_milestone", "goal_task", "goal_review",
      "goal_decide", "goal_status", "open_vault_folder"]) {
      assert.ok(sent.has(type), `${type} fehlt`);
      assert.match(backend, new RegExp(`"${type}":\\s*"_ws_`), `Backend-Handler für ${type} fehlt`);
    }
  });

  it("Abbrechen und Erreicht fragen nach, Checkboxen sind echte Eingabefelder", () => {
    assert.match(goals, /window\.confirm\(`Ziel „\$\{goal\.title\}“ abbrechen\?/);
    assert.match(goals, /window\.confirm\(`„\$\{goal\.title\}“ als erreicht markieren\?`\)/);
    assert.match(goals, /type: "checkbox"/);
    assert.match(html, /\.sp-check\{/);
    assert.match(html, /\.msg\.goal-card\{/);
  });

  it("Zieldatei 39: Art, Frist, Planinhalte, Teilziel-Reihenfolge, Routine erledigt, Abschluss und Archiv", () => {
    const sent = new Set([...goals.matchAll(/send\(\{ type: "([a-z_]+)"/g)].map((m) => m[1]));
    for (const type of ["goal_update", "goal_routine_done", "goal_archive"]) {
      assert.ok(sent.has(type), `${type} fehlt`);
      assert.match(backend, new RegExp(`"${type}":\\s*"_ws_`), `Backend-Handler für ${type} fehlt`);
    }
    for (const key of ["open_questions", "assumptions", "resources", "risks", "decision_points", "blockers"]) {
      assert.match(goals, new RegExp(`\\["${key}", "`), `Planfeld ${key} fehlt`);
    }
    assert.match(goals, /Annahmen \(unbestätigt\)/);
    assert.match(goals, /kind: kind\.value, due: due\.value, repeat_days: repeat\.value\.trim\(\), effort: effort\.value/);
    assert.match(goals, /milestones: milestoneRows\.map\(\(r\) => \(\{ id: r\.id, due: r\.due\.value, after: r\.after\.value \}\)\)/);
    assert.match(goals, /type: "date"/);
    assert.match(goals, /goal\.status === "achieved" \? closingBox\(goal, send\) : null/);
    assert.match(goals, /window\.confirm\(`„\$\{goal\.title\}“ mit Abschluss archivieren\?/);
    assert.match(goals, /closing_note: note\.value/);
  });

  it("nie innerHTML/eval", () => {
    assert.ok(!/\.innerHTML\s*=/.test(goals));
    assert.ok(!/\beval\s*\(/.test(goals));
  });
});

describe("Daumen hoch/runter unter Antworten (Phosphor statt Emoji, Produktreife Schritt 3)", () => {
  it("nur bei gültiger turn_id, per createElement, schickt WS feedback", () => {
    assert.match(app, /function renderFeedback\(bubble, data\)/);
    assert.match(app, /\/\^\[a-z0-9\]\{6,32\}\$\/i\.test\(data\.turn_id\)/);
    assert.match(app, /send\(\{ type: "feedback", turn_id: data\.turn_id, rating \}\)/);
    assert.match(app, /\["up", "thumbs-up", "Gute Antwort"\], \["down", "thumbs-down", "Schlechte Antwort"\]/);
    assert.match(backend, /"feedback":\s*"_ws_feedback"/);
    assert.match(backend, /ANSWER_META_KEYS = \([^)]*"turn_id"/);
  });

  it("auch gestreamte Antworten bekommen die Knöpfe, ein erneutes Rendern stapelt nichts", () => {
    assert.match(app, /renderAnswerMeta\(el, data\);\s*\r?\n\s*renderFeedback\(el, data\);/);
    assert.match(app, /querySelectorAll\("\.msg-feedback"\)\.forEach\(\(old\) => old\.remove\(\)\)/);
    assert.match(html, /\.msg-feedback\{/);
  });
});

describe("Models-Panel: Fugu · Jev · Colibri", () => {
  it("zeigt Router-Modus, Training, Ensemble, Jev und Colibri", () => {
    assert.match(models, /P\.section\("Fugu · Jev · Colibri", \[fugu\]\)/);
    assert.match(models, /\["off", "aus"\],\s*\r?\n\s*\["shadow", /);
    for (const type of ["fugu_status", "fugu_set_mode", "fugu_train", "colibri_test"]) {
      assert.match(models, new RegExp(`type: "${type}"`), type);
      assert.match(backend, new RegExp(`"${type}":\\s*"_ws_`), `Backend-Handler für ${type} fehlt`);
    }
  });

  it("hängt nie null an (CDP-Check 2026-09-26: ohne laufenden Job stand wörtlich 'null' im Panel)", () => {
    assert.match(models, /refs\.fugu\.append\(\.\.\.\[/);
    assert.match(models, /colibriBlock\(ctx, colibri\),\s*\r?\n\s*\]\.filter\(Boolean\)\);/);
  });

  it("Fortschritt eines Fugu-Jobs erscheint als Zeile im Verlauf und verschwindet mit dem Ergebnis", () => {
    assert.match(models, /"fugu_progress", "fugu_result"/);
    assert.match(models, /class: "msg system fugu-progress"/);
    assert.match(models, /progressBubbles\.delete\(data\.id\)/);
  });
});
