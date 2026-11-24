"use strict";

// Ziele-Panel (Nutzer-Auftrag 2026-09-25, Langzeit-Ziel "Goal Engine").
//
// - Oben: neues Ziel anlegen (WS `goal_create`) — Trinity zerlegt es in
//   Teilziele und schlägt ~10 Minuten später einen ersten Schritt vor.
// - Je Ziel: Fortschritt, offener Vorschlag mit Genehmigen/Ablehnen
//   (`goal_decide`), Teilziele und Aufgaben als Checkboxen (`goal_milestone`,
//   `goal_task`), Teilziel ergänzen (`goal_add_milestone`), jetzt prüfen
//   (`goal_review`), pausieren/fortsetzen/erreicht/abbrechen (`goal_status`),
//   Ordner im Vault öffnen (`open_vault_folder`).
// - Zieldatei 39 (2026-11-21): Art (Ziel/Projekt/Routine), Frist, Wiederholung, Blocker, offene Fragen,
//   Annahmen/Risiken („unbestätigt“), Teilziel-Fristen und „wartet auf“ unter „Bearbeiten“ (`goal_update`);
//   Routine „Erledigt“ (`goal_routine_done`); erreichte Ziele mit Abschluss, Fazit und Archiv (`goal_archive`).
// - `goal_proposal` (auch bei geschlossenem Panel): Karte im Verlauf mit
//   Genehmigen/Ablehnen + Punkt am Rail-Button, solange etwas offen ist.
// Alles per createElement/textContent (siehe panels.test.js), nie innerHTML.
(() => {
  const P = window.TrinityPanels;
  if (!P) return;
  const { h, clear } = P;

  const TYPES = [["", "automatisch"], ["personal", "persönlich"], ["business", "geschäftlich"], ["technical", "technisch"]];
  const KIND_LABEL = { research: "Recherche", learn: "Lernen", note: "Notiz", task: "Aufgabe" };
  const STATUS_KIND = { planned: "off", active: "on", paused: "warn", achieved: "cyan", cancelled: "off" };
  // Zieldatei E.5 (2026-11-14): Priorität, Erinnerungs-Takt, Ruhezeiten, messbares Ergebnis, letzte Aktivität.
  const PRIORITIES = [["high", "hoch"], ["normal", "normal"], ["low", "niedrig"]];
  const PRIORITY_KIND = { high: "warn", low: "off" };
  const HOURS = Array.from({ length: 24 }, (_, i) => [String(i), `${String(i).padStart(2, "0")}:00`]);
  // Zieldatei 39 (2026-11-21): Art, Fristen, Planinhalte (nur Genanntes; Trinity-Eigenes ist „unbestätigt“), Abschluss.
  const GOAL_KINDS = [["ziel", "Langzeit-Ziel"], ["projekt", "Projekt"], ["routine", "Routine"]];
  const PLAN_FIELDS = [["open_questions", "Offene Fragen"], ["assumptions", "Annahmen (unbestätigt)"],
    ["resources", "Ressourcen und Abhängigkeiten"], ["risks", "Risiken und Alternativen (unbestätigt)"],
    ["decision_points", "Entscheidungspunkte"], ["blockers", "Blocker"]];
  const dayDe = (iso) => (typeof iso === "string" && /^\d{4}-\d{2}-\d{2}/.test(iso) ? iso.slice(0, 10).split("-").reverse().join(".") : "");
  const lines = (el) => el.value.split("\n").map((s) => s.trim()).filter(Boolean);

  let refs = null;
  let goals = [];
  let vaultOk = true;
  let engine = { quiet_hours: [22, 7], telegram: true, default_review_label: "", review_choices: [] };
  let wallet = { enabled: false, budgets: {} };   // Zieldatei 4.6: Budget je Ziel (wallet_budgets)

  // Zieldatei 4.6 (2026-11-10): Budget je Ziel — daraus zahlt Trinity ohne Rückfrage, nur an freigegebene Empfänger und
  // innerhalb der Grenzen. Setzen ist eine ausdrückliche Handlung des Nutzers (Regel ④); 0 entfernt das Budget.
  function budgetRow(ctx, goal, send) {
    const current = wallet.budgets[goal.slug];
    if (!wallet.enabled) {
      return h("div", { class: "sp-muted sp-small", text: "Budget: zurückgestellt (nicht in 1.0), das Wallet ist aus." });
    }
    const input = h("input", { class: "sp-input", type: "number", attrs: { min: "0", max: "10000", step: "0.5",
      "aria-label": `Budget für ${goal.title} in Euro`, placeholder: "€" } });
    if (current) input.value = String(current.eur);
    const save = h("button", { class: "sp-btn", type: "button", text: "Budget setzen", on: { click: () => {
      const eur = input.value.trim() || "0";
      if (Number(eur) > 0 && !window.confirm(`Trinity darf für „${goal.title}“ bis ${eur} € ohne Rückfrage ausgeben — nur an freigegebene Empfänger und innerhalb deiner Grenzen. Einverstanden?`)) return;
      send({ type: "budget_set", goal: goal.slug, eur, title: goal.title }, "Speichere Budget …");
    } } });
    const info = current ? `Budget ${current.eur} €, noch ${current.left} €` : "Kein Budget: Trinity fragt vor jeder Zahlung.";
    return h("div", { class: "sp-row" }, [h("span", { class: "sp-muted sp-small sp-grow", text: info }), input, save]);
  }
  const pendingDot = () => document.getElementById("goals-pending-dot");

  function updateDot() {
    const dot = pendingDot();
    if (dot) dot.hidden = !goals.some((g) => g.pending);
  }

  function checkRow(ctx, item, onToggle) {
    const box = h("input", { type: "checkbox", attrs: { "aria-label": item.title } });
    box.checked = !!item.done;
    box.addEventListener("change", () => onToggle(box.checked));
    return h("label", { class: `sp-check ${item.done ? "done" : ""}` }, [box, h("span", { text: item.title })]);
  }

  function proposalBox(ctx, goal, proposal) {
    const line = h("div", { class: "sp-status" });
    const decide = (approve) => {
      P.status(line, approve ? "Genehmige …" : "Lehne ab …");
      ctx.send({ type: "goal_decide", proposal_id: proposal.id, approve });
    };
    return h("div", { class: "goal-proposal" }, [
      h("div", { class: "sp-row between" }, [
        h("span", { class: "sp-card-title", text: `Vorschlag: ${proposal.title}` }),
        P.badge(`${KIND_LABEL[proposal.kind] || proposal.kind} · ~${proposal.effort_minutes || 30} min`, "cyan"),
      ]),
      proposal.rationale ? h("div", { class: "sp-muted sp-small", text: proposal.rationale }) : null,
      h("div", { class: "sp-row" }, [
        h("button", { class: "sp-btn primary", type: "button", text: "Genehmigen", on: { click: () => decide(true) } }),
        h("button", { class: "sp-btn", type: "button", text: "Ablehnen", on: { click: () => decide(false) } }),
      ]),
      line,
    ]);
  }

  const select = (label, options, value) => {
    const el = h("select", { class: "sp-select", attrs: { "aria-label": label } }, options.map(([v, l]) => h("option", { value: v, text: l })));
    el.value = value;
    return el;
  };

  // Messbares Ergebnis + Verlauf (backend liefert log neueste zuerst, max. 8).
  function outcomeAndActivity(goal) {
    const criteria = (goal.success_criteria || []).map((c) => h("li", { class: "sp-small", text: c }));
    const log = Array.isArray(goal.log) ? goal.log : [];
    const latest = log[0];
    return [
      h("div", { class: "sp-h" }, [h("span", { text: "Messbares Ergebnis" })]),
      criteria.length ? h("ul", { class: "sp-list" }, criteria)
        : h("div", { class: "sp-empty", text: "Noch nicht festgelegt — unter „Bearbeiten“ ergänzen." }),
      h("div", { class: "sp-muted sp-small", text: latest ? `Letzte Aktivität: ${P.formatDate(latest.at)} — ${latest.text}` : "Noch keine Aktivität." }),
      log.length > 1 ? h("details", { class: "goal-more" }, [
        h("summary", { text: `Verlauf (${log.length})` }),
        h("ul", { class: "sp-list" }, log.map((e) => h("li", { class: "sp-small sp-muted", text: `${P.formatDate(e.at)} — ${e.text}` }))),
      ]) : null,
    ];
  }

  // 39.3: was im Plan steht (Blocker, offene Fragen, Annahmen, …) — leere Abschnitte erscheinen nicht.
  function planInfo(goal) {
    const out = [];
    for (const [key, label] of PLAN_FIELDS) {
      const items = Array.isArray(goal[key]) ? goal[key] : [];
      if (!items.length) continue;
      out.push(h("div", { class: "sp-h" }, [h("span", { text: label })]),
        h("ul", { class: "sp-list" }, items.map((t) => h("li", { class: "sp-small", text: String(t) }))));
    }
    if (goal.effort) out.push(h("div", { class: "sp-muted sp-small", text: `Aufwand (Schätzung, unbestätigt): ${goal.effort}` }));
    return out;
  }

  // Teilziel mit Frist und „wartet auf“ (aus public_state: due, overdue, waiting_on).
  function milestoneHint(m) {
    const parts = [];
    if (m.due) parts.push(`fällig ${dayDe(m.due)}${m.overdue ? " (überfällig)" : ""}`);
    if (m.waiting_on) parts.push(`wartet auf: ${m.waiting_on}`);
    // überfällig in voller Textfarbe statt gedämpft — hebt sich ab, ohne neue Farbe (Akzent nur für Bedeutung).
    return parts.length ? h("div", { class: m.overdue ? "sp-small" : "sp-small sp-muted", text: parts.join(" · ") }) : null;
  }

  // 39.4: Abschluss eines erreichten Ziels — Ergebnisse, Entscheidungen, Offenes aus echten Zuständen, Fazit vom Nutzer.
  function closingBox(goal, send) {
    const closing = goal.closing && typeof goal.closing === "object" ? goal.closing : {};
    const list = (label, items) => [h("div", { class: "sp-h" }, [h("span", { text: label })]),
      Array.isArray(items) && items.length ? h("ul", { class: "sp-list" }, items.map((t) => h("li", { class: "sp-small", text: String(t) })))
        : h("div", { class: "sp-empty", text: "keine" })];
    const note = h("textarea", { class: "sp-input", value: closing.note || "",
      attrs: { rows: "3", maxlength: "1000", "aria-label": `Fazit für ${goal.title}`, placeholder: "Was hat funktioniert, was würdest du anders machen?" } });
    return h("div", { class: "goal-closing" }, [
      h("div", { class: "sp-muted sp-small", text: goal.achieved_at ? `Erreicht am ${P.formatDate(goal.achieved_at)}` : "Erreicht" }),
      ...list("Ergebnisse", closing.results), ...list("Entscheidungen", closing.decisions), ...list("Offen geblieben", closing.open),
      h("div", { class: "sp-muted sp-small", text: "Fazit (optional):" }),
      note,
      h("div", { class: "sp-row" }, [
        h("button", { class: "sp-btn", type: "button", text: "Fazit speichern",
          on: { click: () => send({ type: "goal_update", slug: goal.slug, closing_note: note.value }) } }),
        h("button", { class: "sp-btn primary", type: "button", text: "Archivieren", title: "Mit Abschluss nach Ziele/.archiv verschieben",
          on: { click: () => { if (window.confirm(`„${goal.title}“ mit Abschluss archivieren? (Vault: Ziele/.archiv, rückholbar)`)) send({ type: "goal_archive", slug: goal.slug }, "Archiviere …"); } } }),
      ]),
    ]);
  }

  function editBox(goal, send) {
    const priority = select(`Priorität für ${goal.title}`, PRIORITIES, goal.priority || "normal");
    const reviewOptions = [["", `Standard (${engine.default_review_label || "Einstellung"})`]]
      .concat((engine.review_choices || []).map(([hours, label]) => [String(hours), label]));
    const review = select(`Erinnerung für ${goal.title}`, reviewOptions, goal.review_hours === null || goal.review_hours === undefined ? "" : String(goal.review_hours));
    const horizon = h("input", { class: "sp-input sp-grow", type: "text", value: goal.horizon || "",
      attrs: { maxlength: "80", placeholder: "z.B. bis Juni", "aria-label": `Zeitrahmen für ${goal.title}` } });
    const criteria = h("textarea", { class: "sp-input", value: (goal.success_criteria || []).join("\n"),
      attrs: { rows: "3", maxlength: "1700", "aria-label": `Messbares Ergebnis für ${goal.title}, eins je Zeile`, placeholder: "21,1 km am Stück\nunter 2:15 h" } });
    // 39.2/39.3: Art, Frist, Wiederholung, Planinhalte (eins je Zeile), Aufwand, Teilziel-Fristen und -Abhängigkeiten.
    const kind = select(`Art von ${goal.title}`, GOAL_KINDS, goal.kind || "ziel");
    const due = h("input", { class: "sp-input", type: "date", value: dayDe(goal.due) ? goal.due.slice(0, 10) : "",
      attrs: { "aria-label": `Frist für ${goal.title}` } });
    const repeat = h("input", { class: "sp-input", type: "number", value: goal.repeat_days ? String(goal.repeat_days) : "",
      attrs: { min: "1", max: "365", step: "1", placeholder: "Tage", "aria-label": `Wiederholung von ${goal.title} in Tagen` } });
    const planBoxes = PLAN_FIELDS.map(([key, label]) => [key, label, h("textarea", { class: "sp-input",
      value: (Array.isArray(goal[key]) ? goal[key] : []).join("\n"),
      attrs: { rows: "2", maxlength: "1100", "aria-label": `${label} für ${goal.title}, eins je Zeile` } })]);
    const effort = h("input", { class: "sp-input sp-grow", type: "text", value: goal.effort || "",
      attrs: { maxlength: "160", placeholder: "z.B. 3 Stunden pro Woche", "aria-label": `Aufwand für ${goal.title}` } });
    const milestoneRows = (goal.milestones || []).map((m) => {
      const mDue = h("input", { class: "sp-input", type: "date", value: dayDe(m.due) ? m.due.slice(0, 10) : "",
        attrs: { "aria-label": `Frist für Teilziel ${m.title}` } });
      const after = select(`Teilziel ${m.title} wartet auf`, [["", "wartet auf nichts"]]
        .concat((goal.milestones || []).filter((o) => o.id !== m.id).map((o) => [o.id, `wartet auf: ${o.title}`])), m.after || "");
      return { id: m.id, title: m.title, due: mDue, after };
    });
    const save = () => send({
      type: "goal_update", slug: goal.slug, priority: priority.value, review_hours: review.value,
      horizon: horizon.value, success_criteria: lines(criteria),
      kind: kind.value, due: due.value, repeat_days: repeat.value.trim(), effort: effort.value,
      ...Object.fromEntries(planBoxes.map(([key, , box]) => [key, lines(box)])),
      milestones: milestoneRows.map((r) => ({ id: r.id, due: r.due.value, after: r.after.value })),
    });
    return h("details", { class: "goal-more" }, [
      h("summary", { text: "Bearbeiten" }),
      h("div", { class: "sp-row" }, [h("span", { class: "sp-muted", text: "Priorität" }), priority, h("span", { class: "sp-muted", text: "Erinnerung" }), review]),
      h("div", { class: "sp-row" }, [h("span", { class: "sp-muted", text: "Art" }), kind, h("span", { class: "sp-muted", text: "Frist" }), due,
        h("span", { class: "sp-muted", text: "Wiederholung (Routine)" }), repeat]),
      h("div", { class: "sp-row" }, [h("span", { class: "sp-muted", text: "Zeitrahmen" }), horizon]),
      h("div", { class: "sp-muted sp-small", text: "Messbares Ergebnis — eins je Zeile, höchstens 8:" }),
      criteria,
      ...planBoxes.flatMap(([, label, box]) => [h("div", { class: "sp-muted sp-small", text: `${label} — eins je Zeile, höchstens 5:` }), box]),
      h("div", { class: "sp-row" }, [h("span", { class: "sp-muted", text: "Aufwand" }), effort]),
      milestoneRows.length ? h("div", { class: "sp-muted sp-small", text: "Teilziele: Frist und Reihenfolge" }) : null,
      ...milestoneRows.map((r) => h("div", { class: "sp-row" }, [h("span", { class: "sp-small sp-grow", text: r.title }), r.due, r.after])),
      h("div", { class: "sp-row" }, [h("button", { class: "sp-btn primary", type: "button", text: "Speichern", on: { click: save } })]),
    ]);
  }

  function reviewLine(goal) {
    let text = `Erinnerung: ${goal.review_label || "Standard"}`;
    if (goal.status === "planned") text += " · startet erst mit „Starten“";
    else if (goal.status === "active" && goal.review_hours !== 0 && goal.next_review) text += ` · nächste Prüfung ${P.formatDate(goal.next_review)}`;
    return h("div", { class: "sp-muted sp-small", text });
  }

  function goalCard(ctx, goal) {
    const line = h("div", { class: "sp-status" });
    const pct = Math.round((goal.progress || 0) * 100);
    const done = (goal.milestones || []).filter((m) => m.done).length;
    const bar = h("div");
    bar.style.width = `${pct}%`;
    const send = (payload, text) => { P.status(line, text || "Speichere …"); ctx.send(payload); };

    const milestones = (goal.milestones || []).flatMap((m) => [checkRow(ctx, m, (checked) =>
      send({ type: "goal_milestone", slug: goal.slug, milestone_id: m.id, done: checked })), milestoneHint(m)]).filter(Boolean);
    const tasks = (goal.tasks || []).map((t) => checkRow(ctx, t, (checked) =>
      send({ type: "goal_task", slug: goal.slug, task_id: t.id, done: checked })));
    const newMilestone = h("input", { class: "sp-input sp-grow", type: "text", attrs: { placeholder: "Teilziel ergänzen", "aria-label": "Teilziel ergänzen", maxlength: "160" } });
    const addMilestone = () => {
      const title = newMilestone.value.trim();
      if (!title) return;
      newMilestone.value = "";
      send({ type: "goal_add_milestone", slug: goal.slug, title });
    };
    newMilestone.addEventListener("keydown", (e) => { if (e.key === "Enter") addMilestone(); });

    const active = goal.status === "active";
    const actions = [
      active ? h("button", { class: "sp-btn", type: "button", text: goal.reviewing ? "Prüft …" : "Jetzt prüfen",
        attrs: goal.reviewing ? { disabled: "disabled" } : {},
        title: "Trinity sucht jetzt den nächsten konkreten Schritt",
        on: { click: () => send({ type: "goal_review", slug: goal.slug, force: !!goal.pending }, "Trinity prüft das Ziel …") } }) : null,
      ["active", "paused", "planned"].includes(goal.status) ? h("button", {
        class: goal.status === "planned" ? "sp-btn primary" : "sp-btn", type: "button",
        text: active ? "Pausieren" : goal.status === "planned" ? "Starten" : "Fortsetzen",
        on: { click: () => send({ type: "goal_status", slug: goal.slug, status: active ? "paused" : "active" }) },
      }) : null,
      goal.status === "paused" ? h("button", { class: "sp-btn", type: "button", text: "Auf geplant",
        title: "Zurück auf „geplant“: keine Prüfung und keine Erinnerung bis zum Start",
        on: { click: () => send({ type: "goal_status", slug: goal.slug, status: "planned" }) } }) : null,
      active && goal.kind === "routine" ? h("button", { class: "sp-btn primary", type: "button", text: "Erledigt",
        title: "Routine für diese Runde erledigt — nächste Fälligkeit rückt weiter",
        on: { click: () => send({ type: "goal_routine_done", slug: goal.slug }) } }) : null,
      active ? h("button", { class: "sp-btn", type: "button", text: "Erreicht ✓",
        on: { click: () => { if (window.confirm(`„${goal.title}“ als erreicht markieren?`)) send({ type: "goal_status", slug: goal.slug, status: "achieved" }); } } }) : null,
      h("button", { class: "sp-btn", type: "button", text: "Ordner", title: "Ziel-Ordner im Vault öffnen",
        on: { click: () => ctx.send({ type: "open_vault_folder", path: `Ziele/${goal.slug}` }) } }),
      goal.status !== "cancelled" ? h("button", { class: "sp-btn danger", type: "button", text: "Abbrechen",
        on: { click: () => { if (window.confirm(`Ziel „${goal.title}“ abbrechen? (landet im Vault unter Ziele/.archiv)`)) send({ type: "goal_status", slug: goal.slug, status: "cancelled" }); } } }) : null,
    ];

    const recent = (goal.recent_proposals || []).slice(0, 3).map((p) => h("li", {
      class: "sp-small sp-muted", text: `${p.status === "done" ? "✓" : p.status === "failed" ? "✗" : "–"} ${p.title}${p.result ? ` — ${p.result}` : ""}`,
    }));

    return h("div", { class: "sp-card goal-card-panel" }, [
      h("div", { class: "sp-row between" }, [
        h("div", { class: "sp-card-title", text: goal.title }),
        h("div", { class: "sp-row" }, [
          goal.kind && goal.kind !== "ziel" ? P.badge(goal.kind_label || goal.kind, "cyan") : null,
          goal.overdue ? P.badge("überfällig", "warn") : null,
          Array.isArray(goal.blockers) && goal.blockers.length ? P.badge(`Blocker ${goal.blockers.length}`, "warn") : null,
          P.badge(goal.type_label || goal.goal_type, "cyan"),
          P.badge(`Priorität ${goal.priority_label || "normal"}`, PRIORITY_KIND[goal.priority] || ""),
          P.badge(goal.status_label || goal.status, STATUS_KIND[goal.status] || ""),
        ]),
      ]),
      goal.why ? h("div", { class: "sp-muted sp-small", text: goal.why }) : null,
      h("div", { class: "sp-progress", attrs: { role: "progressbar", "aria-valuemin": 0, "aria-valuemax": 100, "aria-valuenow": pct } }, [bar]),
      h("div", { class: "sp-muted sp-small", text: `${done} von ${(goal.milestones || []).length} Teilzielen · ${pct} %${goal.horizon ? ` · Horizont ${goal.horizon}` : ""}`
        + `${dayDe(goal.due) ? ` · ${goal.kind === "routine" ? "fällig" : "Frist"} ${dayDe(goal.due)}` : ""}`
        + `${goal.kind === "routine" && goal.repeat_days ? ` · alle ${goal.repeat_days} Tage${dayDe(goal.last_done) ? `, zuletzt ${dayDe(goal.last_done)}` : ""}` : ""}` }),
      reviewLine(goal),
      goal.pending ? proposalBox(ctx, goal, goal.pending) : null,
      ...outcomeAndActivity(goal),
      ...planInfo(goal),
      h("div", { class: "sp-h" }, [h("span", { text: "Teilziele" })]),
      milestones.length ? h("div", { class: "sp-list" }, milestones) : h("div", { class: "sp-empty", text: "Noch keine Teilziele." }),
      active ? h("div", { class: "sp-row" }, [newMilestone, h("button", { class: "sp-btn", type: "button", text: "+", attrs: { "aria-label": "Teilziel hinzufügen" }, on: { click: addMilestone } })]) : null,
      tasks.length ? h("div", { class: "sp-h" }, [h("span", { text: "Aufgaben" })]) : null,
      tasks.length ? h("div", { class: "sp-list" }, tasks) : null,
      recent.length ? h("ul", { class: "sp-list" }, recent) : null,
      goal.status === "active" ? budgetRow(ctx, goal, send) : null,
      ["active", "paused", "planned"].includes(goal.status) ? editBox(goal, send) : null,
      goal.status === "achieved" ? closingBox(goal, send) : null,
      h("div", { class: "sp-row" }, actions),
      line,
    ]);
  }

  function renderEngine() {
    if (!refs) return;
    const [start, end] = engine.quiet_hours;
    refs.quietStart.value = String(start);
    refs.quietEnd.value = String(end);
    const quiet = start === end ? "Keine Ruhezeiten gesetzt." : `In der Ruhezeit hält Trinity Ziel-Nachrichten an Telegram zurück; im HUD erscheinen sie trotzdem.`;
    const push = engine.telegram ? "" : " Telegram für Ziele ist aus (goal_engine.telegram).";
    const cadence = engine.default_review_label ? ` Standard-Erinnerung: ${engine.default_review_label}, je Ziel änderbar.` : "";
    refs.quietInfo.textContent = quiet + push + cadence;
  }

  function renderList(ctx) {
    if (!refs) return;
    clear(refs.list);
    if (!vaultOk) {
      refs.list.appendChild(h("div", { class: "sp-status err", text: "Der Obsidian-Vault ist nicht erreichbar — Ziele werden dort gespeichert." }));
      return;
    }
    if (!goals.length) {
      refs.list.appendChild(h("div", { class: "sp-empty", text: "Noch keine Ziele. Leg oben eins an — oder sag: „Neues Ziel: in einem Jahr einen Halbmarathon laufen“." }));
      return;
    }
    for (const goal of goals) refs.list.appendChild(goalCard(ctx, goal));
  }

  function proposalCard(ctx, data) {
    const line = h("div", { class: "sp-status" });
    const decide = (approve) => {
      P.status(line, approve ? "Genehmige …" : "Lehne ab …");
      ctx.send({ type: "goal_decide", proposal_id: data.id, approve });
    };
    return h("div", { class: "msg goal-card", attrs: { role: "status" } }, [
      h("div", { class: "goal-card-title" }, [P.icon("target", { size: 14 }), `${data.goal_title}`]),
      h("div", { class: "goal-card-text", text: `Vorschlag: ${data.title} (${KIND_LABEL[data.kind] || data.kind}, ~${data.effort_minutes || 30} min)` }),
      data.rationale ? h("div", { class: "sp-muted sp-small", text: data.rationale }) : null,
      h("div", { class: "sp-row" }, [
        h("button", { class: "action-btn", type: "button", text: "Genehmigen", on: { click: () => decide(true) } }),
        h("button", { class: "action-btn", type: "button", text: "Ablehnen", on: { click: () => decide(false) } }),
        h("button", { class: "action-btn", type: "button", text: "Im Ziele-Panel öffnen", on: { click: () => ctx.openPanel("goals") } }),
      ]),
      line,
    ]);
  }

  P.register("goals", {
    title: "Ziele",
    subtitle: "Goal Engine: Trinity arbeitet dauerhaft auf deine Langzeit-Ziele hin",
    messages: ["goals_info", "goal_result", "goal_proposal", "wallet_budgets", "budget_result"],
    open(ctx) {
      const text = h("input", { class: "sp-input sp-grow", type: "text", attrs: { placeholder: "Neues Ziel, z.B. bis Juni Spanisch B1 sprechen", "aria-label": "Neues Ziel", maxlength: "600" } });
      const type = h("select", { class: "sp-select", attrs: { "aria-label": "Art des Ziels" } }, TYPES.map(([v, l]) => h("option", { value: v, text: l })));
      const start = select("Start des Ziels", [["active", "sofort aktiv"], ["planned", "erst planen"]], "active");
      const formLine = h("div", { class: "sp-status" });
      const create = h("button", {
        class: "sp-btn primary", type: "button", text: "Anlegen",
        on: {
          click: () => {
            const value = text.value.trim();
            if (!value) return P.status(formLine, "Bitte ein Ziel eingeben.", "err");
            P.status(formLine, "Trinity zerlegt das Ziel in Teilziele …");
            create.disabled = true;
            ctx.send({ type: "goal_create", text: value, goal_type: type.value || undefined, planned: start.value === "planned" });
          },
        },
      });
      text.addEventListener("keydown", (e) => { if (e.key === "Enter") create.click(); });
      const list = h("div", { class: "sp-list" }, [h("div", { class: "sp-empty", text: "Lade Ziele …" })]);
      const quietStart = select("Ruhezeit ab", HOURS, String(engine.quiet_hours[0]));
      const quietEnd = select("Ruhezeit bis", HOURS, String(engine.quiet_hours[1]));
      const quietLine = h("div", { class: "sp-status" });
      const quietInfo = h("div", { class: "sp-muted sp-small" });
      const saveQuiet = h("button", { class: "sp-btn", type: "button", text: "Speichern", on: { click: () => {
        P.status(quietLine, "Speichere Ruhezeiten …");
        ctx.send({ type: "goal_quiet_set", start: Number(quietStart.value), end: Number(quietEnd.value) });
      } } });
      refs = { text, formLine, create, list, quietStart, quietEnd, quietLine, quietInfo };
      ctx.body.append(
        P.section("Neues Ziel", [
          h("div", { class: "sp-row" }, [text]),
          h("div", { class: "sp-row between" }, [h("div", { class: "sp-row" }, [
            h("span", { class: "sp-muted", text: "Art" }), type, h("span", { class: "sp-muted", text: "Start" }), start]), create]),
          formLine,
          h("div", { class: "sp-muted sp-small", text: "Trinity schlägt je Ziel einen konkreten Schritt vor und macht nichts ohne deine Freigabe. Teilziele kannst du auch direkt in Obsidian abhaken (Vault: Ziele/…/ziel.md)." }),
        ]),
        P.section("Deine Ziele", [list]),
        P.section("Ruhezeiten", [
          h("div", { class: "sp-row" }, [h("span", { class: "sp-muted", text: "Keine Ziel-Erinnerungen per Telegram von" }), quietStart,
            h("span", { class: "sp-muted", text: "bis" }), quietEnd, saveQuiet]),
          quietLine,
          quietInfo,
        ])
      );
      renderEngine();
      ctx.send({ type: "goals_get" });
      ctx.send({ type: "wallet_budgets_get" });
    },
    close() {
      refs = null;
    },
    onConnected(ctx) {
      ctx.send({ type: "goals_get" }); // offener Vorschlag? (Punkt am Rail-Button)
    },
    onMessage(data, ctx) {
      const open = ctx.isOpen("goals");
      switch (data.type) {
        case "goals_info":
          goals = Array.isArray(data.goals) ? data.goals : [];
          vaultOk = data.vault_ok !== false;
          if (Array.isArray(data.quiet_hours) && data.quiet_hours.length === 2) {
            engine = { quiet_hours: data.quiet_hours, telegram: data.telegram !== false,
              default_review_label: data.default_review_label || "", review_choices: Array.isArray(data.review_choices) ? data.review_choices : [] };
          }
          updateDot();
          if (open) { renderEngine(); renderList(ctx); }
          break;
        case "goal_result":
          if (refs && data.action === "quiet_hours") {
            P.status(refs.quietLine, data.message || "", data.ok ? "ok" : "err");
          } else if (refs) {
            P.status(refs.formLine, data.message || "", data.ok ? "ok" : "err");
            refs.create.disabled = false;
            if (data.ok && data.action === "create") refs.text.value = "";
          }
          break;
        case "goal_proposal":
          ctx.appendToTranscript(proposalCard(ctx, data));
          if (open) ctx.send({ type: "goals_get" });
          break;
        case "wallet_budgets":
          wallet = { enabled: !!data.enabled, budgets: data.budgets && typeof data.budgets === "object" ? data.budgets : {} };
          if (open) renderList(ctx);
          break;
        case "budget_result":
          if (refs && !data.ok) P.status(refs.formLine, data.message || "", "err");
          break;
        default:
          break;
      }
    },
  });
})();
