"use strict";

// Panel „Zeitleiste“ (Zieldatei 43, PROTOTYP 2026-11-22): Ereignisse, alte Stände und Szenarien — nur im Kontext
// Personal und nur aus Quellen, die der Nutzer hier freigibt.
//
// - Zeitleiste: Ereignisse aus Zielen, Entscheidungen, Lernzielen und eigene Ereignisse; einzeln ausblendbar.
// - Versionen: alte Stände je Eintrag, zwei Stände vergleichen, Versionen eines Eintrags löschen (das Original
//   bleibt). „erkannt“ heißt: Trinity hat eine Änderung außerhalb von Trinity (z. B. in Obsidian) bemerkt.
// - Szenarien: reine Rechnung aus den Annahmen des Nutzers, keine Vorhersage — am Ziel ändert sich nichts.
// Alles per createElement/textContent (siehe panels.test.js), nie innerHTML.
(() => {
  const P = window.TrinityPanels;
  if (!P) return;
  const { h, clear } = P;

  const SCENARIO_FIELDS = [["hours_per_item", "Aufwand je Teilziel (Stunden)", "z. B. 4"],
    ["hours_per_week", "Zeit pro Woche (Stunden)", "z. B. 3,5"], ["scope_percent", "Umfang in Prozent", "100"],
    ["start", "Start (JJJJ-MM-TT)", "heute"]];
  let refs = null;
  let info = null;
  let compared = null;        // letzte Antwort auf timeline_compare
  let result = null;          // letzte Antwort auf timeline_scenario
  let goalId = "";
  let sent = {};              // zuletzt gerechnete Annahmen je Ziel, damit das Formular sie nach dem Rechnen behält

  const day = (iso) => {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || ""));
    return m ? `${m[3]}.${m[2]}.${m[1]}` : "";
  };
  const days = (n) => (n === null || n === undefined ? "" : `${n > 0 ? "+" : ""}${n} Tage`);

  function update(ctx, payload) {
    ctx.send({ type: "timeline_update", ...payload });
  }

  function renderSources(ctx) {
    const labels = info.source_labels || {};
    const boxes = Object.keys(labels).map((key) => {
      const box = h("input", { type: "checkbox", attrs: { "aria-label": labels[key] } });
      box.checked = !!(info.sources || {})[key];
      return [key, box];
    });
    return P.section("Quellen", [
      h("div", { class: "sp-muted sp-small", text: info.note || "Nur freigegebene Quellen erscheinen hier. Abwählen blendet sie aus und hält nichts Neues mehr fest." }),
      h("div", { class: "sp-muted sp-small", text: "Die Freigabe gilt auch für das Panel „Zusammenhänge“." }),
      ...boxes.map(([key, box]) => h("label", { class: "sp-row" }, [box, h("span", { text: labels[key] })])),
      h("button", { class: "sp-btn", type: "button", text: "Freigabe speichern", on: { click: () => {
        const sources = {};
        for (const [key, box] of boxes) sources[key] = !!box.checked;
        update(ctx, { action: "sources", sources });
      } } }),
    ]);
  }

  function eventRow(ctx, e, button, action) {
    const source = e.source === "own" ? "eigenes" : (info.source_labels || {})[e.source] || e.source;
    return h("div", { class: "sp-row between" }, [
      h("div", { class: "sp-grow sp-small" }, [
        h("div", { text: `${day(e.date)} · ${e.label}` }),
        h("div", { text: e.text }),
        h("div", { class: "sp-muted", text: `Quelle: ${source}` }),
      ]),
      h("button", { class: "sp-btn", type: "button", text: button, on: { click: () => update(ctx, { action, key: e.key }) } }),
    ]);
  }

  function renderEvents(ctx) {
    const events = info.events || [];
    const hidden = info.hidden || [];
    const parts = [P.section(`Zeitleiste (${events.length})`, [
      events.length ? h("div", { class: "sp-list" }, events.map((e) => eventRow(ctx, e, "Ausblenden", "hide")))
        : h("div", { class: "sp-empty", text: "Noch keine Ereignisse." }),
      info.more ? h("div", { class: "sp-muted sp-small", text: `… und ${info.more} ältere.` }) : null,
    ])];
    if (hidden.length) {
      parts.push(P.section(`Ausgeblendet (${hidden.length})`, [
        h("div", { class: "sp-list" }, hidden.map((e) => eventRow(ctx, e, "Einblenden", "unhide"))),
      ]));
    }
    const date = h("input", { class: "sp-input", type: "date", attrs: { "aria-label": "Datum des Ereignisses" } });
    const text = h("input", { class: "sp-input sp-grow", type: "text", attrs: { "aria-label": "Ereignis", placeholder: "z. B. Umzug nach Köln" } });
    const own = (info.own || []).map((e) => h("div", { class: "sp-row between" }, [
      h("div", { class: "sp-grow sp-small", text: `${day(e.date)} — ${e.text}` }),
      h("button", { class: "sp-btn", type: "button", text: "Entfernen", on: { click: () => {
        if (window.confirm(`Eigenes Ereignis „${e.text}“ entfernen?`)) update(ctx, { action: "remove_event", id: e.id });
      } } }),
    ]));
    parts.push(P.section("Eigene Ereignisse", [
      own.length ? h("div", { class: "sp-list" }, own) : null,
      h("div", { class: "sp-row" }, [date, text, h("button", { class: "sp-btn", type: "button", text: "Eintragen", on: { click: () => {
        if (date.value && text.value.trim()) update(ctx, { action: "add_event", date: date.value, text: text.value.trim() });
      } } })]),
    ]));
    return parts;
  }

  function changeLines(changes) {
    if (!changes.length) return [h("div", { class: "sp-muted sp-small", text: "Keine Unterschiede." })];
    return changes.map((c) => {
      if ("old" in c || "new" in c) return h("div", { class: "sp-small", text: `${c.label}: „${c.old ?? ""}“ → „${c.new ?? ""}“` });
      const parts = [...(c.added || []).map((x) => `+ ${x}`), ...(c.removed || []).map((x) => `− ${x}`)];
      if (!parts.length && c.reordered) parts.push("Reihenfolge geändert");
      return h("div", { class: "sp-small" }, [h("div", { text: `${c.label}:` }), ...parts.map((p) => h("div", { text: p }))]);
    });
  }

  function renderVersions(ctx) {
    if (!info.versions_enabled) return null;
    const items = (info.versions || []).map((item) => {
      const option = (v) => h("option", { value: String(v.n), text: `Stand ${v.n + 1}: ${day(v.at)} (${v.how})` });
      const a = h("select", { class: "sp-input", attrs: { "aria-label": `Älterer Stand von ${item.title}` } }, item.versions.map(option));
      const b = h("select", { class: "sp-input", attrs: { "aria-label": `Neuerer Stand von ${item.title}` } }, item.versions.map(option));
      a.value = "0";
      b.value = String(item.versions.length - 1);
      const last = item.versions[item.versions.length - 1] || {};
      const shown = compared && compared.ok && compared.key === item.key;
      return h("div", { class: "sp-card" }, [
        h("div", { class: "sp-card-title", text: `${item.kind_label} · ${item.title}` }),
        h("div", { class: "sp-muted sp-small", text: `${item.versions.length} Stände, zuletzt ${day(last.at)}${item.gone ? ` · ${item.gone_label}` : ""}${item.source_on ? "" : " · Quelle nicht freigegeben, nichts Neues festgehalten"}` }),
        item.versions.length > 1 ? h("div", { class: "sp-row" }, [a, b,
          h("button", { class: "sp-btn", type: "button", text: "Vergleichen", on: { click: () => ctx.send({ type: "timeline_compare", key: item.key, a: Number(a.value), b: Number(b.value) }) } })]) : null,
        shown ? h("div", { class: "sp-list" }, [
          h("div", { class: "sp-small", text: `Stand ${compared.a.n + 1} (${day(compared.a.at)}) → Stand ${compared.b.n + 1} (${day(compared.b.at)})` }),
          ...changeLines(compared.changes || []),
        ]) : null,
        h("button", { class: "sp-btn", type: "button", text: "Versionen löschen", on: { click: () => {
          if (window.confirm(`Alle alten Stände von „${item.title}“ löschen? Das Original bleibt.`)) update(ctx, { action: "delete_versions", key: item.key });
        } } }),
      ]);
    });
    return P.section(`Versionen (${items.length})`, [
      h("div", { class: "sp-muted sp-small", text: "„erkannt“ heißt: Trinity hat eine Änderung außerhalb von Trinity bemerkt, z. B. in Obsidian." }),
      items.length ? h("div", { class: "sp-list" }, items) : h("div", { class: "sp-empty", text: "Noch keine Versionen." }),
    ]);
  }

  function scenarioForm(goal, label, values) {
    const open = (goal.milestones || []).filter((m) => !m.done);
    const fields = SCENARIO_FIELDS.map(([key, text, hint]) => [key, h("input", { class: "sp-input", type: "text", value: values[key] || "",
      attrs: { "aria-label": `${label}: ${text}`, placeholder: hint } }), text]);
    const choice = (key, text) => {
      const el = h("select", { class: "sp-input", attrs: { "aria-label": `${label}: ${text}` } },
        [h("option", { value: "", text: "—" }), ...open.map((m) => h("option", { value: m.id, text: m.title }))]);
      el.value = values[key] || "";
      return [key, el, text];
    };
    const all = [...fields, choice("drop", "Fällt weg"), choice("first", "Vorziehen")];
    const read = () => {
      const out = {};
      for (const [key, el] of all) if (String(el.value || "").trim()) out[key] = String(el.value).trim();
      return out;
    };
    return { read, el: h("div", { class: "sp-list" }, [h("div", { class: "sp-card-title", text: label }),
      ...all.map(([, el, text]) => h("label", { class: "sp-small" }, [h("div", { text }), el]))]) };
  }

  function scenarioLines(s) {
    if (!s.ok) return [h("div", { class: "sp-small", text: s.message || "" })];
    const lines = (s.items || []).map((i) => h("div", { class: "sp-small",
      text: `${i.title}: fertig ${day(i.finish)}${i.due ? ` · Frist ${day(i.due)} · Puffer ${days(i.buffer_days)}` : ""}` }));
    return [
      h("div", { class: "sp-small", text: `Ende: ${day(s.end)}${s.goal_due ? ` · Zielfrist ${day(s.goal_due)} · Puffer ${days(s.buffer_days)}` : ""}` }),
      ...lines,
      (s.blocked || []).length ? h("div", { class: "sp-small", text: `Wartet auf Weggefallenes: ${s.blocked.join(", ")}` }) : null,
      h("div", { class: "sp-muted sp-small", text: `Annahmen: ${(s.assumptions || []).join(" · ")}` }),
      h("div", { class: "sp-muted sp-small", text: `Daten: ${(s.data || []).join(" · ")}` }),
    ];
  }

  function renderScenarios(ctx) {
    if (!info.scenarios_enabled) return null;
    const toggle = h("input", { type: "checkbox", attrs: { "aria-label": "Szenarien an" } });
    toggle.checked = !!info.scenarios;
    toggle.addEventListener("change", () => {
      if (toggle.checked || window.confirm("Szenarien ausschalten? Gespeicherte Annahmen werden vergessen.")) {
        if (!toggle.checked) { sent = {}; result = null; }
        update(ctx, { action: "scenarios", on: !!toggle.checked });
      } else {
        toggle.checked = true;
      }
    });
    const parts = [h("label", { class: "sp-row" }, [toggle, h("span", { text: "Szenarien an" })]),
      h("div", { class: "sp-muted sp-small", text: info.scenario_note || "" })];
    const goals = info.scenario_goals || [];
    if (info.scenarios && !goals.length) parts.push(h("div", { class: "sp-empty", text: "Kein offenes Ziel mit offenen Teilzielen (Quelle Ziele muss freigegeben sein)." }));
    if (info.scenarios && goals.length) {
      if (!goals.some((g) => g.id === goalId)) goalId = goals[0].id;
      const goal = goals.find((g) => g.id === goalId);
      parts.push(h("div", { class: "sp-row" }, goals.map((g) => h("button", { class: "sp-btn", type: "button", text: g.title,
        attrs: { "aria-pressed": String(g.id === goalId) }, on: { click: () => { goalId = g.id; result = null; render(ctx); } } }))));
      const inputs = sent[goal.id] || goal.inputs || {};
      const a = scenarioForm(goal, "Szenario A", inputs.a || {});
      const b = scenarioForm(goal, "Szenario B (optional)", inputs.b || {});
      parts.push(a.el, b.el, h("div", { class: "sp-row" }, [
        h("button", { class: "sp-btn", type: "button", text: "Rechnen", on: { click: () => {
          const av = a.read();
          const bv = b.read();
          sent[goal.id] = { a: av, b: bv };
          ctx.send({ type: "timeline_scenario", id: goal.id, a: av, b: Object.keys(bv).length ? bv : null });
        } } }),
        h("button", { class: "sp-btn", type: "button", text: "Annahmen vergessen", on: { click: () => { result = null; delete sent[goal.id]; update(ctx, { action: "scenario_forget", id: goal.id }); } } }),
      ]));
      if (result && result.ok && result.goal === goal.title) {
        parts.push(h("div", { class: "sp-card" }, [
          h("div", { class: "sp-card-title", text: result.note || "" }),
          h("div", { class: "sp-card-title", text: "Szenario A" }), ...scenarioLines(result.a),
          result.b ? h("div", { class: "sp-card-title", text: "Szenario B" }) : null,
          ...(result.b ? scenarioLines(result.b) : []),
          result.diff && result.diff.rows ? h("div", { class: "sp-small", text: `B gegenüber A: Ende ${days(result.diff.end_diff)}` }) : null,
          ...((result.diff && result.diff.rows) || []).map((r) => h("div", { class: "sp-small",
            text: `${r.title}: ${day(r.a)} → ${r.b ? day(r.b) : "fällt weg"}${r.diff === null ? "" : ` (${days(r.diff)})`}` })),
        ]));
      }
    }
    return P.section("Szenarien", parts);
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
    for (const part of [renderSources(ctx), ...renderEvents(ctx), renderVersions(ctx), renderScenarios(ctx)]) {
      if (part) refs.body.appendChild(part);
    }
  }

  P.register("timeline", {
    title: "Zeitleiste",
    subtitle: "Ereignisse, alte Stände und Szenarien — nur aus Quellen, die du freigibst",
    messages: ["timeline_info", "timeline_saved", "timeline_compared", "timeline_scenario_result"],
    open(ctx) {
      refs = { body: h("div"), status: h("div", { class: "sp-status", attrs: { "aria-live": "polite" } }) };
      ctx.body.append(refs.status, refs.body);
      render(ctx);
      ctx.send({ type: "timeline_get" });
    },
    close() {
      refs = null;
      compared = null;
      result = null;
      sent = {};
    },
    onMessage(data, ctx) {
      if (data.type === "timeline_compared") {
        compared = data;
        if (!data.ok && refs) P.status(refs.status, data.message || "", "err");
      } else if (data.type === "timeline_scenario_result") {
        result = data;
        if (refs) P.status(refs.status, data.ok ? "" : data.message || "", data.ok ? "ok" : "err");
      } else {
        info = data;
        if (data.type === "timeline_saved" && refs) P.status(refs.status, data.message || "", data.ok ? "ok" : "err");
      }
      if (ctx.isOpen("timeline")) render(ctx);
    },
  });
})();
