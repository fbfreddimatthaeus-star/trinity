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
// - `goal_proposal` (auch bei geschlossenem Panel): Karte im Verlauf mit
//   Genehmigen/Ablehnen + Punkt am Rail-Button, solange etwas offen ist.
// Alles per createElement/textContent (siehe panels.test.js), nie innerHTML.
(() => {
  const P = window.TrinityPanels;
  if (!P) return;
  const { h, clear } = P;

  const TYPES = [["", "automatisch"], ["personal", "persönlich"], ["business", "geschäftlich"], ["technical", "technisch"]];
  const KIND_LABEL = { research: "Recherche", learn: "Lernen", note: "Notiz", task: "Aufgabe" };
  const STATUS_KIND = { active: "on", paused: "warn", achieved: "cyan", cancelled: "off" };

  let refs = null;
  let goals = [];
  let vaultOk = true;
  let wallet = { enabled: false, budgets: {} };   // Zieldatei 4.6: Budget je Ziel (wallet_budgets)

  // Zieldatei 4.6 (2026-11-10): Budget je Ziel — daraus zahlt Trinity ohne Rückfrage, nur an freigegebene Empfänger und
  // innerhalb der Grenzen. Setzen ist eine ausdrückliche Handlung des Nutzers (Regel ④); 0 entfernt das Budget.
  function budgetRow(ctx, goal, send) {
    const current = wallet.budgets[goal.slug];
    if (!wallet.enabled) {
      return h("div", { class: "sp-muted sp-small", text: "Budget: geht, sobald das Wallet an ist (Panel Wallet)." });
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

  function goalCard(ctx, goal) {
    const line = h("div", { class: "sp-status" });
    const pct = Math.round((goal.progress || 0) * 100);
    const done = (goal.milestones || []).filter((m) => m.done).length;
    const bar = h("div");
    bar.style.width = `${pct}%`;
    const send = (payload, text) => { P.status(line, text || "Speichere …"); ctx.send(payload); };

    const milestones = (goal.milestones || []).map((m) => checkRow(ctx, m, (checked) =>
      send({ type: "goal_milestone", slug: goal.slug, milestone_id: m.id, done: checked })));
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
      goal.status === "active" || goal.status === "paused" ? h("button", {
        class: "sp-btn", type: "button", text: active ? "Pausieren" : "Fortsetzen",
        on: { click: () => send({ type: "goal_status", slug: goal.slug, status: active ? "paused" : "active" }) },
      }) : null,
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
        h("div", { class: "sp-row" }, [P.badge(goal.type_label || goal.goal_type, "cyan"), P.badge(goal.status_label || goal.status, STATUS_KIND[goal.status] || "")]),
      ]),
      goal.why ? h("div", { class: "sp-muted sp-small", text: goal.why }) : null,
      h("div", { class: "sp-progress", attrs: { role: "progressbar", "aria-valuemin": 0, "aria-valuemax": 100, "aria-valuenow": pct } }, [bar]),
      h("div", { class: "sp-muted sp-small", text: `${done} von ${(goal.milestones || []).length} Teilzielen · ${pct} %${goal.horizon ? ` · Horizont ${goal.horizon}` : ""}` }),
      goal.pending ? proposalBox(ctx, goal, goal.pending) : null,
      h("div", { class: "sp-h" }, [h("span", { text: "Teilziele" })]),
      milestones.length ? h("div", { class: "sp-list" }, milestones) : h("div", { class: "sp-empty", text: "Noch keine Teilziele." }),
      active ? h("div", { class: "sp-row" }, [newMilestone, h("button", { class: "sp-btn", type: "button", text: "+", attrs: { "aria-label": "Teilziel hinzufügen" }, on: { click: addMilestone } })]) : null,
      tasks.length ? h("div", { class: "sp-h" }, [h("span", { text: "Aufgaben" })]) : null,
      tasks.length ? h("div", { class: "sp-list" }, tasks) : null,
      recent.length ? h("ul", { class: "sp-list" }, recent) : null,
      goal.status === "active" ? budgetRow(ctx, goal, send) : null,
      h("div", { class: "sp-row" }, actions),
      line,
    ]);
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
      h("div", { class: "goal-card-title", text: `🎯 ${data.goal_title}` }),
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
      const formLine = h("div", { class: "sp-status" });
      const create = h("button", {
        class: "sp-btn primary", type: "button", text: "Anlegen",
        on: {
          click: () => {
            const value = text.value.trim();
            if (!value) return P.status(formLine, "Bitte ein Ziel eingeben.", "err");
            P.status(formLine, "Trinity zerlegt das Ziel in Teilziele …");
            create.disabled = true;
            ctx.send({ type: "goal_create", text: value, goal_type: type.value || undefined });
          },
        },
      });
      text.addEventListener("keydown", (e) => { if (e.key === "Enter") create.click(); });
      const list = h("div", { class: "sp-list" }, [h("div", { class: "sp-empty", text: "Lade Ziele …" })]);
      refs = { text, formLine, create, list };
      ctx.body.append(
        P.section("Neues Ziel", [
          h("div", { class: "sp-row" }, [text]),
          h("div", { class: "sp-row between" }, [h("div", { class: "sp-row" }, [h("span", { class: "sp-muted", text: "Art" }), type]), create]),
          formLine,
          h("div", { class: "sp-muted sp-small", text: "Trinity schlägt je Ziel einen konkreten Schritt vor und macht nichts ohne deine Freigabe. Teilziele kannst du auch direkt in Obsidian abhaken (Vault: Ziele/…/ziel.md)." }),
        ]),
        P.section("Deine Ziele", [list])
      );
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
          updateDot();
          if (open) renderList(ctx);
          break;
        case "goal_result":
          if (refs) {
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
