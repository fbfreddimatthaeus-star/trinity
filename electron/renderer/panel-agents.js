"use strict";

// 2026-11-18 (Zieldatei 27.3, 28.1, PE-2): Agentenverwaltung. Jeder Agent hat einen Vertrag — Stufen, Modelle,
// Werkzeuge, Gedächtnisbereiche, Grenzen, nötige Freigaben. Was er tatsächlich darf, entscheidet die Policy Engine;
// „Testen“ zeigt genau das. Anlegen, Ändern, Status, Kopie, Import und Wiederherstellen darf nur der Nutzer
// (Stufe Verwalten). Eingebaute Agenten sind nur lesbar. Darunter das Audit-Protokoll (ADR 0003).
// Schritt 20: eigene, aktive Agenten laufen auf „Starten“ oder nach ihrem Zeitplan; das letzte Ergebnis steht
// auf der Karte (agent_run / agent_runs), der Lauf selbst unter Aufgaben.
// Schritt 23 (28.4, 28.5): feste Abnahme im Vertrag (Länge, Wörter, JSON), die Trinity nach jedem Lauf prüft, und
// je Agent ein Laufprotokoll (Zeit, Version, Modell, Dauer, Versuche, Kosten, Freigaben, Abnahme), ohne Ergebnistext.
(() => {
  const P = window.TrinityPanels;
  if (!P) return;
  const { h, clear } = P;
  const STATUS = { active: ["aktiv", "on"], paused: ["pausiert", "warn"], disabled: ["abgeschaltet", ""] };
  const DECISION = { allow: ["erlaubt", "on"], ask: ["fragt dich", "warn"], deny: ["verboten", ""] };
  const DAYS = [["mon", "Mo"], ["tue", "Di"], ["wed", "Mi"], ["thu", "Do"], ["fri", "Fr"], ["sat", "Sa"], ["sun", "So"]];
  const OUTCOME = { completed: ["erledigt", "on"], failed: ["fehlgeschlagen", "warn"], cancelled: ["abgebrochen", ""] };
  const ACCEPT = { passed: ["Abnahme bestanden", "on"], failed: ["Abnahme nicht bestanden", "warn"] };
  let view = null;
  let agents = [];
  let catalog = { levels: [], tools: [], memory_areas: [], models: [] };
  let editing = null;
  let runs = {};
  let runLog = {};

  const labelOf = (list, id) => (list.find((x) => x.id === id) || {}).label || id;
  const line = (title, values) => (values && values.length
    ? h("div", { class: "sp-muted sp-small", text: `${title}: ${values.join(", ")}` }) : null);

  function btn(text, onClick, primary) {
    return h("button", { class: `sp-btn${primary ? " primary" : ""}`, type: "button", text, on: { click: onClick } });
  }

  function schedule(agent) {
    const s = agent.schedule;
    if (!s || !s.time) return null;
    const days = (s.days || []).length === DAYS.length ? "jeden Tag" : DAYS.filter(([d]) => (s.days || []).includes(d)).map(([, t]) => t).join(", ");
    return h("div", { class: "sp-muted sp-small", text: `Zeitplan: ${s.time} · ${days}` });
  }

  function rules(c) {
    if (!c) return [];
    return [c.min_chars ? `mindestens ${c.min_chars} Zeichen` : "", c.max_chars ? `höchstens ${c.max_chars} Zeichen` : "",
      ...(c.must_contain || []).map((w) => `enthält „${w}“`), ...(c.must_not_contain || []).map((w) => `ohne „${w}“`),
      c.json ? "gültiges JSON" : ""].filter(Boolean);
  }

  const when = (at) => String(at || "").slice(5, 16).replace("T", " ");

  function entryLine(e) {
    const parts = [when(e.at), e.origin, `v${e.version ?? 1}`, e.model || "kein Modell", `${e.seconds ?? 0} s`,
      `Versuch ${e.attempts ?? 1}/${e.max_attempts ?? 1}`, `${Number(e.cost_eur || 0).toFixed(2)} €`,
      (OUTCOME[e.status] || [e.status])[0], (ACCEPT[e.acceptance] || [""])[0]];
    if ((e.approvals || []).length) parts.push(`Freigaben: ${e.approvals.map((a) => `${a.model} ${a.granted ? "erteilt" : "abgelehnt"}`).join(", ")}`);
    return h("li", { class: "sp-small sp-mono", title: [...(e.failures || []), e.error].filter(Boolean).join("; "), text: parts.filter(Boolean).join(" · ") });
  }

  function showRun(id) {
    const box = view?.list.querySelector(`[data-run-for="${CSS.escape(String(id))}"]`);
    const log = runLog[id] || [];
    const run = runs[id] || log[0];
    if (!box || !run) return;
    const [label, tone] = OUTCOME[run.status] || [run.status, ""];
    const accepted = ACCEPT[run.acceptance];
    clear(box);
    box.append(...[
      h("div", { class: "sp-row between sp-small" }, [
        h("span", { class: "sp-mono", text: `Letzter Lauf ${when(run.at)} · ${run.origin || ""} · ${run.model || "kein Modell"}` }),
        h("span", {}, [P.badge(label, tone), accepted ? P.badge(accepted[0], accepted[1]) : null])]),
      run.text ? h("textarea", { class: "sp-input sp-small", value: run.text, attrs: { rows: "4", readonly: "", "aria-label": "Ergebnis" } }) : null,
      run.error ? h("div", { class: "sp-muted sp-small", text: run.error }) : null,
      log.length ? h("details", {}, [h("summary", { class: "sp-small", text: `Laufprotokoll (${log.length})` }), h("ul", { class: "sp-list" }, log.map(entryLine))]) : null,
    ].filter(Boolean));
  }

  function showRuns() {
    for (const id of new Set([...Object.keys(runs), ...Object.keys(runLog)])) showRun(id);
  }

  function runner(agent, ctx) {
    if (agent.builtin || agent.status !== "active") return null;
    const input = h("input", { class: "sp-input", type: "text", attrs: { placeholder: "Auftrag (leer: sein Ziel)", "aria-label": `Auftrag für ${agent.name}`, maxlength: "2000" } });
    return h("div", { class: "sp-row" }, [input, btn("Starten", () => ctx.send({ type: "agent_op", op: "run", id: agent.id, input: input.value }), true)]);
  }

  function card(agent, ctx) {
    const [label, tone] = STATUS[agent.status] || [agent.status, ""];
    const memory = Object.entries(agent.memory_areas || {}).map(([k, v]) => `${k} (${v === "write" ? "schreiben" : "lesen"})`);
    const actions = [btn("Testen", () => ctx.send({ type: "agent_op", op: "test", id: agent.id })),
      btn("Duplizieren", () => ctx.send({ type: "agent_op", op: "duplicate", id: agent.id })),
      btn("Exportieren", () => ctx.send({ type: "agent_op", op: "export", id: agent.id }))];
    if (!agent.builtin) {
      actions.unshift(btn("Bearbeiten", () => openForm(agent)));
      for (const s of ["active", "paused", "disabled"].filter((s) => s !== agent.status)) {
        actions.push(btn(STATUS[s][0], () => ctx.send({ type: "agent_op", op: "status", id: agent.id, status: s })));
      }
    }
    const versions = (agent.history || []).map((v) => h("li", { class: "sp-row between sp-small" }, [
      h("span", { class: "sp-mono", text: `v${v.version} · ${String(v.at || "").slice(0, 16).replace("T", " ")}` }),
      btn("Wiederherstellen", () => ctx.send({ type: "agent_op", op: "restore", id: agent.id, version: v.version }))]));
    return h("li", { class: "sp-card", attrs: { "data-agent": agent.id } }, [
      h("div", { class: "sp-row between" }, [h("span", { text: `${agent.name} — ${agent.role || ""}` }), P.badge(label, tone)]),
      h("div", { class: "sp-muted sp-small", text: `${agent.origin} · Version ${agent.version} · Eigentümer ${agent.owner}` }),
      agent.goal ? h("div", { class: "sp-small", text: agent.goal }) : null,
      line("Stufen", (agent.levels || []).map((l) => labelOf(catalog.levels, l))),
      line("Fragt vorher bei", (agent.approvals || []).map((l) => labelOf(catalog.levels, l))),
      line("Modelle", agent.models), line("Werkzeuge", (agent.tools || []).map((t) => labelOf(catalog.tools, t))),
      line("Gedächtnis", memory), schedule(agent), line("Feste Abnahme", rules(agent.checks)),
      runner(agent, ctx),
      h("div", { attrs: { "data-run-for": agent.id } }),
      h("div", { class: "sp-row" }, actions),
      versions.length ? h("details", {}, [h("summary", { class: "sp-small", text: "Versionen" }), h("ul", { class: "sp-list" }, versions)]) : null,
      h("ul", { class: "sp-list", attrs: { "data-test-for": agent.id } }),
    ].filter(Boolean));
  }

  function checks(items, chosen) {
    return items.map((item) => {
      const input = h("input", { type: "checkbox", attrs: { "aria-label": item.label, "data-id": item.id } });
      input.checked = chosen.includes(item.id);
      return h("label", { class: "sp-small sp-row" }, [input, item.label]);
    });
  }

  const picked = (box) => [...box.querySelectorAll("input[type=checkbox]")].filter((i) => i.checked).map((i) => i.dataset.id);

  function openForm(agent) {
    editing = agent || null;
    if (!view) return;
    const a = agent || { levels: ["read"], tools: [], models: [], memory_areas: {}, approvals: [], limits: {} };
    const text = (value, placeholder, max) => h("input", { class: "sp-input", type: "text", value: value || "", attrs: { placeholder, "aria-label": placeholder, maxlength: String(max || 300) } });
    const num = (value, label) => h("input", { class: "sp-input", type: "number", value: String(value ?? ""), attrs: { "aria-label": label } });
    const f = {
      name: text(a.name, "Name", 60), role: text(a.role, "Rolle", 80), goal: text(a.goal, "Ziel"),
      models: text((a.models || []).join(", "), "Modelle, z. B. ollama/qwen2.5:7b"),
      levels: h("div", {}, checks(catalog.levels, a.levels || [])),
      approvals: h("div", {}, checks(catalog.levels, a.approvals || [])),
      tools: h("div", {}, checks(catalog.tools, a.tools || [])),
      memory: catalog.memory_areas.map((area) => {
        const sel = h("select", { class: "sp-input", attrs: { "aria-label": `Gedächtnis ${area}`, "data-area": area } },
          [["", "kein Zugriff"], ["read", "lesen"], ["write", "schreiben"]].map(([v, t]) => h("option", { value: v, text: t })));
        sel.value = (a.memory_areas || {})[area] || "";
        return h("label", { class: "sp-small sp-row between" }, [area, sel]);
      }),
      cost: num(a.limits?.cost_eur_per_day ?? 0, "Kosten je Tag in Euro"), runtime: num(a.limits?.runtime_min ?? 30, "Laufzeit in Minuten"),
      retries: num(a.retries ?? 1, "Wiederholungen"),
      time: h("input", { class: "sp-input", type: "time", value: a.schedule?.time || "", attrs: { "aria-label": "Uhrzeit (leer: kein Zeitplan)" } }),
      days: h("div", { class: "sp-row" }, checks(DAYS.map(([id, label]) => ({ id, label })), a.schedule?.days || [])),
      input: text(a.input_format, "Eingabeformat"), output: text(a.output_format, "Ausgabeformat"), acceptance: text(a.acceptance, "Abnahmekriterien"),
      minChars: num(a.checks?.min_chars ?? "", "Mindestens Zeichen (leer: egal)"), maxChars: num(a.checks?.max_chars ?? "", "Höchstens Zeichen (leer: egal)"),
      mustContain: text((a.checks?.must_contain || []).join(", "), "Muss enthalten (Komma-getrennt)", 900),
      mustNot: text((a.checks?.must_not_contain || []).join(", "), "Darf nicht enthalten (Komma-getrennt)", 900),
      json: h("div", {}, checks([{ id: "json", label: "Antwort ist gültiges JSON" }], a.checks?.json ? ["json"] : [])),
    };
    view.form.fields = f;
    clear(view.form);
    view.form.append(
      h("div", { class: "sp-small", text: agent ? `Bearbeiten: ${agent.name} (wird Version ${agent.version + 1})` : "Neuer Agent (startet pausiert)" }),
      f.name, f.role, f.goal, f.models,
      h("div", { class: "sp-small", text: "Stufen" }), f.levels,
      h("div", { class: "sp-small", text: "Vorher fragen bei" }), f.approvals,
      h("div", { class: "sp-small", text: "Werkzeuge" }), f.tools,
      h("details", {}, [h("summary", { class: "sp-small", text: "Gedächtnisbereiche" }), ...f.memory]),
      h("div", { class: "sp-row" }, [h("span", { class: "sp-small", text: "€/Tag" }), f.cost, h("span", { class: "sp-small", text: "Minuten" }), f.runtime, h("span", { class: "sp-small", text: "Wiederholungen" }), f.retries]),
      f.input, f.output, f.acceptance,
      h("div", { class: "sp-small", text: "Feste Abnahme (prüft Trinity nach jedem Lauf)" }), h("div", { class: "sp-row" }, [f.minChars, f.maxChars]),
      f.mustContain, f.mustNot, f.json,
      h("div", { class: "sp-small", text: "Zeitplan (Uhrzeit; kein Tag gewählt heißt jeden Tag)" }), f.time, f.days,
      h("div", { class: "sp-row" }, [btn("Speichern", () => save(), true), btn("Abbrechen", () => { editing = null; clear(view.form); })]),
    );
  }

  function save() {
    const f = view?.form.fields;
    if (!f) return;
    const memory = {};
    for (const label of f.memory) { const sel = label.querySelector("select"); if (sel.value) memory[sel.dataset.area] = sel.value; }
    const csv = (v) => v.split(",").map((m) => m.trim()).filter(Boolean);
    view.ctx.send({ type: "agent_save", agent: {
      id: editing ? editing.id : "", name: f.name.value, role: f.role.value, goal: f.goal.value,
      models: f.models.value.split(",").map((m) => m.trim()).filter(Boolean),
      levels: picked(f.levels), approvals: picked(f.approvals), tools: picked(f.tools), memory_areas: memory,
      limits: { cost_eur_per_day: Number(f.cost.value), runtime_min: Number(f.runtime.value) }, retries: Number(f.retries.value),
      input_format: f.input.value, output_format: f.output.value, acceptance: f.acceptance.value,
      checks: { min_chars: Number(f.minChars.value), max_chars: Number(f.maxChars.value), must_contain: csv(f.mustContain.value), must_not_contain: csv(f.mustNot.value), json: picked(f.json).includes("json") },
      schedule: f.time.value ? { time: f.time.value, days: picked(f.days) } : null,
    } });
  }

  function render(ctx) {
    if (!view) return;
    clear(view.list);
    for (const agent of agents) view.list.appendChild(card(agent, ctx));
    showRuns();
    if (!agents.length) view.list.appendChild(h("li", { class: "sp-empty", text: "Keine Agenten." }));
  }

  function renderAudit(list, entries, empty) {
    clear(list);
    for (const e of entries) {
      const [label, tone] = DECISION[e.decision] || [e.decision, ""];
      list.appendChild(h("li", { class: "sp-row between sp-small" }, [
        h("span", { class: "sp-mono", text: `${String(e.at || "").slice(5, 16).replace("T", " ")} ${e.actor} · ${e.action} ${e.resource || ""}` }),
        h("span", { title: e.rule_id || "" }, [P.badge(label, tone)])]));
    }
    if (!entries.length) list.appendChild(h("li", { class: "sp-empty", text: empty }));
  }

  P.register("agents", {
    title: "Agenten",
    subtitle: "Verträge und was jeder Agent wirklich darf (27.3, 28.1)",
    messages: ["agents_info", "agent_test", "agent_export", "audit_info", "agent_run", "agent_runs"],
    open(ctx) {
      const raw = h("textarea", { class: "sp-input", attrs: { rows: "4", placeholder: "Exportierten Agenten (JSON) einfügen", "aria-label": "Import" } });
      view = {
        ctx,
        status: h("div", { class: "sp-muted sp-small", attrs: { role: "status" } }),
        list: h("ul", { class: "sp-list" }, [h("li", { class: "sp-empty", text: "Lade …" })]),
        form: h("div", { class: "sp-card" }),
        exported: h("textarea", { class: "sp-input sp-mono", attrs: { rows: "6", readonly: "", "aria-label": "Export" } }),
        audit: h("ul", { class: "sp-list" }),
        keys: h("ul", { class: "sp-list" }),
      };
      view.exported.hidden = true;
      ctx.body.append(
        P.section("Agenten", [view.status, view.list,
          h("div", { class: "sp-muted sp-small", text: "Eigene, aktive Agenten laufen auf „Starten“ oder nach ihrem Zeitplan, mit den Modellen aus ihrem Vertrag. Werkzeuge und Gedächtnis nutzt ein Lauf noch nicht. Nach jedem Lauf prüft Trinity die feste Abnahme. Das Laufprotokoll steht auf der Karte, ohne Ergebnistext. Was er darf, entscheidet die Policy Engine — „Testen“ zeigt es." })]),
        P.section("Neu oder bearbeiten", [h("div", { class: "sp-row" }, [btn("Neuer Agent", () => openForm(null), true)]), view.form]),
        P.section("Import und Export", [raw, btn("Importieren", () => ctx.send({ type: "agent_op", op: "import", raw: raw.value })), view.exported]),
        P.section("Audit-Protokoll", [view.audit, h("div", { class: "sp-muted sp-small", text: "Jede Entscheidung der Policy Engine, ohne Inhalte. Nur Anhängen, keine Rotation." }),
          h("div", { class: "sp-small", text: "Schlüsselzugriffe" }), view.keys,
          h("div", { class: "sp-muted sp-small", text: "Welcher Dienst welchen Schlüssel gelesen, gespeichert oder gelöscht hat, mit Zeit. Nie der Wert. Lesen steht höchstens einmal je Stunde da." })]),
      );
      ctx.send({ type: "agents_get" });
      ctx.send({ type: "audit_get" });
    },
    close() {
      view = null;
      editing = null;
    },
    onMessage(data, ctx) {
      if (data.type === "agents_info") {
        agents = Array.isArray(data.agents) ? data.agents : [];
        if (data.runs) runs = data.runs;
        if (data.run_log) runLog = data.run_log;
        if (data.catalog) catalog = data.catalog;
        render(ctx);
        if (view) {
          view.status.textContent = data.enabled === false ? "Agentenverwaltung ist ausgeschaltet (agents.enabled)." : (data.message || "");
          if (data.ok) { editing = null; clear(view.form); ctx.send({ type: "audit_get" }); }
        }
      } else if (data.type === "agent_test" && view) {
        const box = view.list.querySelector(`[data-test-for="${CSS.escape(String(data.id || ""))}"]`);
        if (!box) return;
        clear(box);
        for (const row of data.rows || []) {
          const [label, tone] = DECISION[row.decision] || [row.decision, ""];
          box.appendChild(h("li", { class: "sp-row between sp-small", title: row.reason || "" }, [h("span", { text: row.what }), P.badge(label, tone)]));
        }
      } else if (data.type === "agent_run" || data.type === "agent_runs") {
        if (data.runs) runs = data.runs;
        if (data.run_log) runLog = data.run_log;
        if (data.type === "agent_run" && view) view.status.textContent = data.message || "";
        showRuns();
      } else if (data.type === "agent_export" && view) {
        view.exported.hidden = false;
        view.exported.value = data.json || "";
      } else if (data.type === "audit_info" && view) {
        renderAudit(view.audit, Array.isArray(data.entries) ? data.entries : [], "Noch keine Entscheidung protokolliert.");
        renderAudit(view.keys, Array.isArray(data.keys) ? data.keys : [], "Noch kein Schlüsselzugriff protokolliert.");
      }
    },
  });
})();
