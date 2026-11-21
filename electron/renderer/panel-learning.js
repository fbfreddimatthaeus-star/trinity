"use strict";

// Panel „Lernen“ (Zieldatei 41, PROTOTYP 2026-11-22): Lernziele des Nutzers — nur im Kontext Personal.
//
// - Lernprofil (Themen, Vorwissen, Lernformen, Zeit, offene Fragen), Plan zum Abhaken, Lernkarten mit Quelle.
// - Abfrage der fälligen Karten: Vorderseite → „Antwort zeigen“ → der Nutzer bewertet sich selbst (gewusst /
//   teilweise / nicht gewusst). Trinity bewertet nie, der Fortschritt zählt nur diese Angaben und Häkchen.
// - Vorschläge von Trinity nur auf Wunsch, als „Vorschlag (Trinity, unbestätigt)“ — erst „Übernehmen“ macht sie
//   zu Plan-Schritten oder Karten.
// Alles per createElement/textContent (siehe panels.test.js), nie innerHTML.
(() => {
  const P = window.TrinityPanels;
  if (!P) return;
  const { h, clear } = P;

  const PROFILE = [["topics", "Themen und Teilkompetenzen"], ["known", "Vorwissen (von dir bestätigt)"],
    ["forms", "Bevorzugte Lernformen"], ["questions", "Offene Fragen und Lücken"]];
  const GRADE_KEYS = ["gewusst", "teilweise", "nicht"];
  let refs = null;
  let info = null;
  let selected = "";
  let quiz = null;            // { id, card, shown } solange eine Abfrage läuft

  const lines = (el) => el.value.split("\n").map((s) => s.trim()).filter(Boolean);

  function update(ctx, payload) {
    ctx.send({ type: "learning_update", ...payload });
  }

  function nextDue(goal) {
    return (goal.cards || []).find((c) => c.due_now) || null;
  }

  function renderQuiz(ctx, goal) {
    const due = (goal.cards || []).filter((c) => c.due_now);
    if (!quiz || quiz.id !== goal.id) {
      return P.section(`Abfrage (${due.length} fällig)`, [
        h("div", { class: "sp-muted sp-small", text: info.note || "" }),
        due.length ? h("button", { class: "sp-btn", type: "button", text: "Abfrage starten",
          on: { click: () => { const card = nextDue(goal); quiz = card ? { id: goal.id, card: card.id, shown: false } : null; render(ctx); } } })
          : h("div", { class: "sp-muted sp-small", text: "Heute ist keine Karte fällig." }),
      ]);
    }
    const card = (goal.cards || []).find((c) => c.id === quiz.card);
    if (!card) {
      quiz = null;
      return renderQuiz(ctx, goal);
    }
    const grades = info.grades || {};
    return P.section(`Abfrage (${due.length} fällig)`, [
      h("div", { class: "sp-card-title", text: card.front }),
      quiz.shown ? h("div", { text: card.back }) : null,
      quiz.shown && card.source ? h("div", { class: "sp-muted sp-small", text: `Quelle: ${card.source}` }) : null,
      quiz.shown
        ? h("div", { class: "sp-row" }, GRADE_KEYS.map((g) => h("button", { class: "sp-btn", type: "button", text: grades[g] || g,
          on: { click: () => update(ctx, { action: "grade", id: goal.id, item: card.id, grade: g }) } })))
        : h("button", { class: "sp-btn", type: "button", text: "Antwort zeigen", on: { click: () => { quiz.shown = true; render(ctx); } } }),
      h("button", { class: "sp-btn", type: "button", text: "Abfrage beenden", on: { click: () => { quiz = null; render(ctx); } } }),
      h("div", { class: "sp-muted sp-small", text: info.note || "" }),
    ]);
  }

  function renderGoal(ctx, goal) {
    const profile = goal.profile || {};
    const boxes = PROFILE.map(([key, label]) => [key, label, h("textarea", { class: "sp-input", value: (profile[key] || []).join("\n"),
      attrs: { rows: "3", "aria-label": label, placeholder: "eine Angabe pro Zeile" } })]);
    const time = h("input", { class: "sp-input sp-grow", type: "text", value: profile.time || "",
      attrs: { "aria-label": "Zeit pro Woche", placeholder: "z. B. 3 Stunden" } });
    const profileSection = P.section("Lernprofil", [
      ...boxes.map(([, label, el]) => h("label", { class: "sp-small" }, [h("div", { text: label }), el])),
      h("label", { class: "sp-small" }, [h("div", { text: "Zeit pro Woche" }), time]),
      h("button", { class: "sp-btn", type: "button", text: "Profil speichern", on: { click: () => {
        const payload = { action: "profile", id: goal.id, time: time.value };
        for (const [key, , el] of boxes) payload[key] = lines(el);
        update(ctx, payload);
      } } }),
    ]);

    const steps = (goal.plan || []).map((s) => {
      const box = h("input", { type: "checkbox", attrs: { "aria-label": s.text } });
      box.checked = !!s.done;
      box.addEventListener("change", () => update(ctx, { action: "step_toggle", id: goal.id, item: s.id, done: box.checked }));
      return h("div", { class: "sp-row between" }, [
        h("label", { class: "sp-row sp-grow" }, [box, h("span", { text: s.text + (s.origin === "vorschlag" ? " (von Trinity vorgeschlagen)" : "") })]),
        h("button", { class: "sp-btn", type: "button", text: "Entfernen", on: { click: () => update(ctx, { action: "step_delete", id: goal.id, item: s.id }) } }),
      ]);
    });
    const newStep = h("input", { class: "sp-input sp-grow", type: "text", attrs: { "aria-label": "Neuer Schritt", placeholder: "Neuer Schritt" } });
    const planSection = P.section("Plan", [
      steps.length ? h("div", { class: "sp-list" }, steps) : h("div", { class: "sp-muted sp-small", text: "Noch keine Schritte." }),
      h("div", { class: "sp-row" }, [newStep, h("button", { class: "sp-btn", type: "button", text: "Hinzufügen", on: { click: () => {
        if (newStep.value.trim()) update(ctx, { action: "step_add", id: goal.id, text: newStep.value.trim() });
      } } })]),
    ]);

    const cards = (goal.cards || []).map((c) => h("div", { class: "sp-row between" }, [
      h("div", { class: "sp-grow sp-small" }, [
        h("div", { text: `${c.front} — ${c.back}` }),
        h("div", { class: "sp-muted", text: `Quelle: ${c.source || "keine"} · Fach ${c.box} · fällig ${c.due}${c.last ? ` · zuletzt ${c.last}` : ""}` }),
      ]),
      h("button", { class: "sp-btn", type: "button", text: "Entfernen", on: { click: () => update(ctx, { action: "card_delete", id: goal.id, item: c.id }) } }),
    ]));
    const front = h("input", { class: "sp-input sp-grow", type: "text", attrs: { "aria-label": "Frage", placeholder: "Frage (Vorderseite)" } });
    const back = h("input", { class: "sp-input sp-grow", type: "text", attrs: { "aria-label": "Antwort", placeholder: "Antwort (Rückseite)" } });
    const source = h("input", { class: "sp-input sp-grow", type: "text", attrs: { "aria-label": "Quelle", placeholder: "Quelle (Buch, Seite, Link)" } });
    const cardSection = P.section(`Karten (${cards.length})`, [
      cards.length ? h("div", { class: "sp-list" }, cards) : h("div", { class: "sp-muted sp-small", text: "Noch keine Karten." }),
      front, back, source,
      h("button", { class: "sp-btn", type: "button", text: "Karte hinzufügen", on: { click: () => {
        if (front.value.trim() && back.value.trim()) {
          update(ctx, { action: "card_add", id: goal.id, front: front.value.trim(), back: back.value.trim(), source: source.value.trim() });
        }
      } } }),
    ]);

    const proposals = (goal.proposals || []).map((p) => h("div", { class: "sp-row between" }, [
      h("div", { class: "sp-grow sp-small" }, [
        h("div", { class: "sp-muted", text: `${info.proposal_label || "Vorschlag"} · ${p.kind === "card" ? "Karte" : "Schritt"}` }),
        h("div", { text: p.kind === "card" ? `${p.front} — ${p.back}` : p.text }),
      ]),
      h("button", { class: "sp-btn", type: "button", text: "Übernehmen", on: { click: () => update(ctx, { action: "accept", id: goal.id, item: p.id }) } }),
      h("button", { class: "sp-btn", type: "button", text: "Verwerfen", on: { click: () => update(ctx, { action: "reject", id: goal.id, item: p.id }) } }),
    ]));
    const propose = (kind) => () => {
      if (refs) P.status(refs.status, "Trinity denkt nach … (lokal, kann bis zu zwei Minuten dauern)", "");
      ctx.send({ type: "learning_propose", id: goal.id, kind });
    };
    const proposalSection = P.section("Vorschläge von Trinity", [
      h("div", { class: "sp-muted sp-small", text: "Nur auf Wunsch. Trinity erfindet keine Prüfungsanforderungen — prüf jeden Vorschlag, bevor du ihn übernimmst." }),
      proposals.length ? h("div", { class: "sp-list" }, proposals) : null,
      h("div", { class: "sp-row" }, [
        h("button", { class: "sp-btn", type: "button", text: "Plan vorschlagen", on: { click: propose("plan") } }),
        h("button", { class: "sp-btn", type: "button", text: "Karten vorschlagen", on: { click: propose("cards") } }),
      ]),
    ]);

    const prog = goal.progress || {};
    return [
      P.section(goal.title, [
        goal.area_label ? h("div", { class: "sp-muted sp-small", text: `Bereich: ${goal.area_label}` }) : null,
        h("div", { class: "sp-small", text: prog.text || "" }),
        h("button", { class: "sp-btn", type: "button", text: "Lernziel löschen", on: { click: () => {
          if (window.confirm(`Lernziel „${goal.title}“ in den Papierkorb (Lernen/.trash) verschieben?`)) {
            update(ctx, { action: "delete", id: goal.id });
          }
        } } }),
      ]),
      renderQuiz(ctx, goal), planSection, cardSection, proposalSection, profileSection,
    ];
  }

  function render(ctx) {
    if (!refs) return;
    clear(refs.body);
    if (!info) {
      refs.body.appendChild(h("div", { class: "sp-empty", text: "Lade …" }));
      return;
    }
    if (info.blocked) {
      refs.body.appendChild(h("div", { class: "sp-empty", text: info.blocked }));
      return;
    }
    const goals = info.goals || [];
    if (!goals.some((g) => g.id === selected)) selected = goals.length ? goals[0].id : "";
    const title = h("input", { class: "sp-input sp-grow", type: "text", attrs: { "aria-label": "Neues Lernziel", placeholder: "Neues Lernziel, z. B. Statistik-Klausur" } });
    refs.body.appendChild(P.section("Lernziele", [
      goals.length ? h("div", { class: "sp-row" }, goals.map((g) => {
        const due = (g.cards || []).filter((c) => c.due_now).length;
        return h("button", { class: "sp-btn", type: "button", text: `${g.title}${due ? ` (${due} fällig)` : ""}`,
          attrs: { "aria-pressed": String(g.id === selected) }, on: { click: () => { selected = g.id; render(ctx); } } });
      })) : h("div", { class: "sp-empty", text: "Noch kein Lernziel. Leg eins an oder sag „Ich will … lernen“." }),
      h("div", { class: "sp-row" }, [title, h("button", { class: "sp-btn", type: "button", text: "Anlegen", on: { click: () => {
        if (title.value.trim()) update(ctx, { action: "create", title: title.value.trim() });
      } } })]),
    ]));
    const goal = goals.find((g) => g.id === selected);
    if (goal) for (const part of renderGoal(ctx, goal)) refs.body.appendChild(part);
  }

  P.register("learning", {
    title: "Lernen",
    subtitle: "Lernziele, Plan, Karten mit Wiederholung in Abständen — du bewertest dich selbst",
    messages: ["learning_info", "learning_saved"],
    open(ctx) {
      refs = { body: h("div"), status: h("div", { class: "sp-status", attrs: { "aria-live": "polite" } }) };
      ctx.body.append(refs.status, refs.body);
      render(ctx);
      ctx.send({ type: "learning_get" });
    },
    close() {
      refs = null;
      quiz = null;
    },
    onMessage(data, ctx) {
      info = data;
      if (data.created) selected = data.created;   // neu angelegtes Lernziel gleich zeigen
      if (quiz) {
        // nach einer Bewertung gleich die nächste fällige Karte zeigen
        const goal = (data.goals || []).find((g) => g.id === quiz.id);
        const card = goal ? nextDue(goal) : null;
        quiz = card ? { id: goal.id, card: card.id, shown: card.id === quiz.card ? quiz.shown : false } : null;
      }
      if (ctx.isOpen("learning")) render(ctx);
      if (data.type === "learning_saved" && refs) P.status(refs.status, data.message || "", data.ok ? "ok" : "err");
    },
  });
})();
