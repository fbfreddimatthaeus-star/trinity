"use strict";

// Operations Center (Zieldatei 46.4 und 56.3, Produktreife Schritt 5a, PROTOTYP hinter ui.navigation_v2):
// Aufgaben und Workflows an einer Stelle, in den sieben Zuständen aus 46.4. Das Backend bildet die Zustände ab
// (backend/services/ops_center.py, ops_get -> ops_info), das Panel zeigt sie nur. Freigaben bleiben in der Inbox:
// hier steht nur ein Verweis dorthin. Knöpfe nur, wo der TaskManager oder der Workflow es unterstützt.
(function (root, factory) {
  // Browser: window.TrinityOpsView; Node: require() für electron/test/panel-ops.test.js
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.TrinityOpsView = factory();
})(typeof self !== "undefined" ? self : this, () => {
  const STATES = ["Wartend", "Aktiv", "Freigabe erforderlich", "Blockiert", "Fehlgeschlagen", "Abgebrochen", "Abgeschlossen"];
  const OPEN = STATES.slice(0, 4);
  const BADGE = {
    "Wartend": "off", "Aktiv": "on", "Freigabe erforderlich": "warn", "Blockiert": "warn",
    "Fehlgeschlagen": "err", "Abgebrochen": "off", "Abgeschlossen": "ok",
  };

  function durationText(seconds) {
    const n = Number(seconds);
    if (seconds === null || seconds === undefined || !Number.isFinite(n) || n < 0) return "–";
    if (n < 60) return `${Math.round(n)} s`;
    if (n < 3600) return `${Math.floor(n / 60)} min ${Math.round(n % 60)} s`;
    return `${Math.floor(n / 3600)} h ${Math.floor((n % 3600) / 60)} min`;
  }

  // 46.4: Kosten nur, wo sie verlässlich sind — ohne gemessenen Verbrauch ein Strich, nie eine geschätzte Null
  function costText(row) {
    const tokens = Number(row.tokens) || 0;
    const cost = Number(row.cost_usd) || 0;
    if (tokens <= 0 && cost <= 0) return "–";
    const parts = [];
    if (tokens > 0) parts.push(`${tokens.toLocaleString("de-DE")} Tokens`);
    parts.push(cost > 0 ? `${cost.toFixed(4).replace(".", ",")} $` : "kostenlos");
    return parts.join(" · ");
  }

  function timeText(iso) {
    const m = /T(\d{2}:\d{2})/.exec(String(iso || ""));
    return m ? m[1] : "–";
  }

  // Neu holen nur, wenn sich eine Aufgabe oder ein Workflow im Zustand ändert, nicht bei jedem Fortschritt
  function signature(data) {
    if (data.type === "task_update") return (data.tasks || []).map((t) => `${t.task_id}:${t.status}`).join("|");
    if (data.type === "workflows_info") return (data.items || []).map((w) => `${w.id}:${w.status}:${w.version}`).join("|");
    return "";
  }

  // vorhandene Nachrichten, keine neuen: task_* (TaskManager) und workflow_cancel (Workflow-Pilot)
  function actions(row) {
    const c = row.controls || {};
    const out = [];
    if (c.pause) out.push({ label: "Pause", msg: { type: "task_pause", task_id: row.task_id } });
    if (c.resume) out.push({ label: "Weiter", msg: { type: "task_resume", task_id: row.task_id } });
    if (c.cancel) {
      out.push({
        label: "Abbrechen", danger: true,
        msg: row.kind === "workflow" ? { type: "workflow_cancel", id: row.workflow_id } : { type: "task_cancel", task_id: row.task_id },
      });
    }
    if (c.retry) out.push({ label: "Wiederholen", msg: { type: "task_retry", task_id: row.task_id } });
    return out;
  }

  function counts(rows) {
    const n = Object.fromEntries(STATES.map((s) => [s, 0]));
    for (const r of rows) if (r.state in n) n[r.state] += 1;
    return STATES.filter((s) => n[s] > 0).map((s) => `${n[s]} ${s}`).join(" · ");
  }

  return { STATES, OPEN, BADGE, durationText, costText, timeText, signature, actions, counts };
});

(() => {
  if (typeof window === "undefined") return;
  const P = window.TrinityPanels;
  const V = window.TrinityOpsView;
  if (!P || !V) return;
  const { h, clear } = P;
  let lists = null;
  let summary = null;
  let status = null;
  let rows = [];
  const opened = new Set();     // aufgeklappte Details überleben das Neuzeichnen
  const seen = {};

  function details(row) {
    const steps = (row.steps || []).map((u) => h("li", { class: "sp-small" }, [
      h("span", { class: "sp-mono", text: `${V.timeText(u.at)} ` }), u.message || "",
    ]));
    const history = (row.history || []).map((e) => h("li", { class: "sp-small" }, [
      h("span", { class: "sp-mono", text: `${V.timeText(e.at)} ` }), `${e.status} (${e.actor})${e.reason ? `: ${e.reason}` : ""}`,
    ]));
    const box = h("details", { attrs: { "data-ops": row.id } }, [
      h("summary", { class: "sp-small", text: "Details" }),
      h("div", { class: "sp-muted sp-small", text: `Lauf ${row.task_id || "–"}${row.workflow_id ? ` · Workflow ${row.workflow_id}` : ""}` }),
      row.retry_of ? h("div", { class: "sp-muted sp-small", text: `Wiederholung von Lauf ${row.retry_of}` }) : null,
      row.next_step ? h("div", { class: "sp-small", text: `Nächster Schritt: ${row.next_step}` }) : null,
      row.result ? h("div", { class: "sp-small" }, ["Ergebnis: ", h("span", { class: "sp-mono", text: row.result })]) : null,
      steps.length ? h("div", { class: "sp-small", text: "Schritte" }) : null,
      steps.length ? h("ul", { class: "sp-list" }, steps) : null,
      history.length ? h("div", { class: "sp-small", text: "Verlauf des Workflows" }) : null,
      history.length ? h("ul", { class: "sp-list" }, history) : null,
      !steps.length && !history.length ? h("div", { class: "sp-muted sp-small", text: "Noch keine Schritte gemeldet." }) : null,
    ]);
    box.open = opened.has(row.id);
    box.addEventListener("toggle", () => (box.open ? opened.add(row.id) : opened.delete(row.id)));
    return box;
  }

  function card(row, ctx) {
    const meta = [
      `Verantwortlich: ${row.responsible || "Trinity"}`,
      `Beteiligt: ${(row.agents || []).join(", ") || "–"}`,
      `Modell: ${(row.models || []).join(", ") || "–"}`,
    ];
    const timing = [`Start ${V.timeText(row.started_at)}`, `Dauer ${V.durationText(row.duration_s)}`, `Kosten ${V.costText(row)}`];
    if (row.attempt > 1) timing.push(`Versuch ${row.attempt} von ${row.max_attempts}`);
    const buttons = V.actions(row).map((a) => h("button", {
      class: a.danger ? "sp-btn danger" : "sp-btn", type: "button", text: a.label,
      on: { click: () => ctx.send(a.msg) },
    }));
    if (row.inbox) {
      buttons.push(h("button", {
        class: "sp-btn primary", type: "button", text: "In der Inbox öffnen",
        on: { click: () => document.getElementById("nav2-inbox-btn")?.click() },
      }));
    }
    return h("li", { class: "sp-card", attrs: { "data-ops-row": row.id } }, [
      h("div", { class: "sp-row between" }, [
        h("strong", { text: row.title || row.type_label || "Aufgabe" }),
        P.badge(row.state, V.BADGE[row.state] || "off"),
      ]),
      h("div", { class: "sp-muted sp-small", text: `${row.kind === "workflow" ? "Workflow" : row.type_label || "Aufgabe"}${row.retry_of ? " · Wiederholung" : ""}` }),
      row.reason ? h("div", { class: "sp-small", text: `Grund: ${row.reason}` }) : null,
      h("div", { class: "sp-muted sp-small", text: meta.join(" · ") }),
      h("div", { class: "sp-mono", text: timing.join(" · ") }),
      buttons.length ? h("div", { class: "sp-row" }, buttons) : null,
      details(row),
    ]);
  }

  function render(ctx) {
    if (!lists) return;
    clear(lists.open);
    clear(lists.done);
    for (const row of rows) (V.OPEN.includes(row.state) ? lists.open : lists.done).appendChild(card(row, ctx));
    if (!lists.open.childElementCount) lists.open.appendChild(h("li", { class: "sp-empty", text: "Nichts in Arbeit." }));
    if (!lists.done.childElementCount) lists.done.appendChild(h("li", { class: "sp-empty", text: "Seit dem Start nichts beendet." }));
    summary.textContent = V.counts(rows) || "Keine Aufgaben seit dem Start.";
  }

  P.register("ops", {
    title: "Operations Center",
    subtitle: "PROTOTYP · Aufgaben und Workflows an einer Stelle, nur im Speicher",
    messages: ["ops_info", "task_update", "workflows_info", "task_control_result", "workflow_error", "context_info"],
    open(ctx) {
      lists = { open: h("ul", { class: "sp-list" }, [h("li", { class: "sp-empty", text: "Lade …" })]), done: h("ul", { class: "sp-list" }) };
      summary = h("div", { class: "sp-muted sp-small", text: "" });
      status = h("div", { class: "sp-status", attrs: { role: "status" } });
      ctx.body.append(
        P.section("Überblick", [
          summary,
          h("div", { class: "sp-row" }, [
            h("button", { class: "sp-btn", type: "button", text: "Aktualisieren", on: { click: () => ctx.send({ type: "ops_get" }) } }),
            h("button", { class: "sp-btn ghost", type: "button", text: "Inbox", on: { click: () => document.getElementById("nav2-inbox-btn")?.click() } }),
            h("button", { class: "sp-btn ghost", type: "button", text: "Antwort-Traces", on: { click: () => ctx.openPanel("traces") } }),
          ]),
          status,
        ]),
        P.section("In Arbeit", [lists.open]),
        P.section("Beendet", [lists.done]),
      );
      ctx.send({ type: "ops_get" });
    },
    close() {
      lists = null;
      summary = null;
      status = null;
    },
    onMessage(data, ctx) {
      if (!lists) return;
      if (data.type === "ops_info") {
        rows = Array.isArray(data.items) ? data.items : [];
        ctx.setTitle("Operations Center", `PROTOTYP · Kontext ${data.context_label || data.context || "–"} · nur im Speicher`);
        render(ctx);
      } else if (data.type === "task_update" || data.type === "workflows_info") {
        const sig = V.signature(data);
        if (seen[data.type] !== sig) {
          seen[data.type] = sig;
          ctx.send({ type: "ops_get" });
        }
      } else if (data.type === "task_control_result" || data.type === "workflow_error") {
        const failed = data.ok === false || data.type === "workflow_error";
        P.status(status, failed ? data.text || data.error || "Das ging gerade nicht." : "", failed ? "err" : "");
        ctx.send({ type: "ops_get" });
      } else if (data.type === "context_info") {
        ctx.send({ type: "ops_get" });
      }
    },
  });
})();
