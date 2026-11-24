"use strict";

// Vorschlag c (2026-11-16): Workflow-Pilot nach Zieldatei v6.0 17 (ADR 0004). Ein Workflow ist hier ein
// Recherche-Auftrag mit Ergebnisbericht. Er startet im Kontext der Kopfzeile (Personal oder Work), der Bericht landet
// im Datenraum dieses Kontexts (Personal: Vault, Work: eigener Ordner außerhalb des Vaults). Fertig heißt „review“:
// du nimmst an oder weist begründet zurück. Die Liste kommt vom Backend (workflows_get -> workflows_info, jede
// Änderung kommt von selbst nach) und zeigt nur die Workflows des aktiven Kontexts.
(() => {
  const P = window.TrinityPanels;
  if (!P) return;
  const { h, clear } = P;
  const STATUS = {
    queued: ["wartet", "warn"], in_progress: ["läuft", "on"], blocked: ["blockiert", "warn"], review: ["prüfen", "warn"],
    completed: ["angenommen", "on"], rejected: ["zurückgewiesen", ""], cancelled: ["abgebrochen", ""], expired: ["abgelaufen", ""],
  };
  let view = null;
  let ctxName = "personal";
  let items = [];
  let processing = "";   // 18.4: wo der Kontext zusammenfasst (Backend: workflows.processing)
  // Produktreife 5d (46.6): mit ui.action_preview erst die Vorschau, dann Start nur mit ihrem Plan-Hash
  let previewRequired = false;
  let pending = null;    // { topic, preview } aus workflow_preview_info

  function card(item, ctx) {
    const [label, tone] = STATUS[item.status] || [item.status, ""];
    const actions = [];
    if (item.status === "review") {
      const reason = h("input", { class: "sp-input", attrs: { type: "text", placeholder: "Grund (zum Zurückweisen)", "aria-label": "Grund" } });
      actions.push(
        h("button", { class: "sp-btn primary", type: "button", text: "Annehmen", on: { click: () => ctx.send({ type: "workflow_decide", id: item.id, accept: true }) } }),
        reason,
        h("button", { class: "sp-btn", type: "button", text: "Zurückweisen", on: { click: () => ctx.send({ type: "workflow_decide", id: item.id, accept: false, reason: reason.value }) } }),
      );
    } else if (["queued", "in_progress", "blocked"].includes(item.status)) {
      actions.push(h("button", { class: "sp-btn", type: "button", text: "Abbrechen", on: { click: () => ctx.send({ type: "workflow_cancel", id: item.id }) } }));
    }
    const history = (item.history || []).map((e) =>
      h("li", { class: "sp-small sp-mono", text: `v${e.version} ${String(e.at || "").slice(11, 16)} ${e.status} · ${e.actor}${e.reason ? ` — ${e.reason}` : ""}` }));
    return h("li", { class: "sp-card", attrs: { "data-workflow": item.id } }, [
      h("div", { class: "sp-row between" }, [h("span", { text: item.title }), P.badge(label, tone)]),
      item.status === "in_progress" && item.progress > 0
        ? h("div", { class: "sp-muted sp-small", text: `${Math.round(item.progress * 100)} %` }) : null,
      item.reason ? h("div", { class: "sp-muted sp-small", text: item.reason }) : null,
      item.location ? h("div", { class: "sp-muted sp-small", text: `Verarbeitet: ${item.location}${item.model ? ` (${item.model})` : ""}` }) : null,
      item.report ? h("div", { class: "sp-mono sp-small", text: `Bericht: ${item.report}` }) : null,
      actions.length ? h("div", { class: "sp-row" }, actions) : null,
      history.length ? h("details", {}, [h("summary", { class: "sp-small", text: "Verlauf" }), h("ul", { class: "sp-list" }, history)]) : null,
    ].filter(Boolean));
  }

  function render(ctx) {
    if (!view) return;
    clear(view.list);
    view.ctx.textContent = (ctxName === "work" ? "Work — Bericht in den Work-Ordner, nie in den Vault" : "Personal — Bericht in den Vault")
      + (processing ? ` · Zusammenfassung: ${processing}` : "");
    const mine = items.filter((i) => i.context === ctxName);
    for (const item of mine) view.list.appendChild(card(item, ctx));
    if (!mine.length) view.list.appendChild(h("li", { class: "sp-empty", text: "Noch kein Workflow in diesem Kontext." }));
  }

  function start(ctx) {
    const topic = view?.topic.value.trim();
    if (!topic) return;
    view.error.textContent = "";
    if (previewRequired) {
      ctx.send({ type: "workflow_preview", topic });
      return;
    }
    ctx.send({ type: "workflow_start", kind: "research", topic });
  }

  function showPreview(ctx) {
    if (!view) return;
    clear(view.preview);
    if (!pending || !window.TrinityActionPreview) return;
    const plan = pending;
    view.preview.append(
      window.TrinityActionPreview.render(document, plan.preview),
      h("div", { class: "sp-row" }, [
        h("button", { class: "sp-btn primary", type: "button", text: "Starten (dieser Plan)",
          on: { click: () => ctx.send({ type: "workflow_start", kind: "research", topic: plan.topic, plan_hash: plan.preview.plan_hash }) } }),
        h("button", { class: "sp-btn", type: "button", text: "Abbrechen", on: { click: () => { pending = null; showPreview(ctx); } } }),
      ]),
    );
  }

  P.register("workflows", {
    title: "Workflows",
    subtitle: "Pilot: Recherche-Bericht mit Prüfung (Zieldatei 17)",
    messages: ["workflows_info", "workflow_started", "workflow_error", "context_info", "workflow_preview_info"],
    open(ctx) {
      const topic = h("input", { class: "sp-input", attrs: { type: "text", maxlength: "200", placeholder: "Thema, z. B. Wärmepumpen im Altbau", "aria-label": "Thema" },
        on: { keydown: (e) => { if (e.key === "Enter") start(ctx); } } });
      view = {
        topic,
        ctx: h("div", { class: "sp-muted sp-small" }),
        error: h("div", { class: "sp-muted sp-small", attrs: { role: "status" } }),
        preview: h("div", {}),
        list: h("ul", { class: "sp-list" }, [h("li", { class: "sp-empty", text: "Lade …" })]),
      };
      ctx.body.append(
        P.section("Neuer Recherche-Bericht", [
          view.ctx,
          h("div", { class: "sp-row" }, [topic, h("button", { class: "sp-btn primary", type: "button", text: "Starten", on: { click: () => start(ctx) } })]),
          view.error,
          view.preview,
          h("div", { class: "sp-muted sp-small", text: "Sucht in Wikipedia/DuckDuckGo und fasst zusammen. Ergebnis wartet auf deine Prüfung." }),
        ]),
        P.section("Workflows", [view.list]),
      );
      ctx.send({ type: "workflows_get" });
    },
    close() {
      view = null;
      pending = null;
    },
    onMessage(data, ctx) {
      if (data.type === "workflows_info") {
        items = Array.isArray(data.items) ? data.items : [];
        if (data.context) ctxName = data.context;
        if (typeof data.processing === "string") processing = data.processing;
        previewRequired = data.preview_required === true;
        render(ctx);
        if (view && data.enabled === false) view.error.textContent = "Workflows sind ausgeschaltet (workflows.enabled).";
      } else if (data.type === "context_info") {
        ctxName = data.context === "work" ? "work" : "personal";
        if (typeof data.processing === "string") processing = data.processing;
        render(ctx);
      } else if (data.type === "workflow_error" && view) {
        view.error.textContent = data.text || "Ging nicht.";
      } else if (data.type === "workflow_started" && view) {
        view.topic.value = "";
        pending = null;
        showPreview(ctx);
      } else if (data.type === "workflow_preview_info" && view) {
        pending = { topic: data.topic, preview: data.preview || {} };
        showPreview(ctx);
      }
    },
  });
})();
