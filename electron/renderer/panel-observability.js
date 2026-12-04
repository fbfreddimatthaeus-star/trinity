"use strict";

// Produktive Observability im Trinity-HUD (Ersatz für prototypes/observability):
// Zeigt echte Laufzeit-, Modell-, Token-, Budget- und Routing-Daten via `observability_get`.
(() => {
  const P = window.TrinityPanels;
  if (!P) return;
  const { h, clear } = P;
  let refs = null;
  let timer = null;

  function fmtUsd(v) {
    const n = Number(v);
    return Number.isFinite(n) ? `$${n.toFixed(4)}` : "–";
  }

  function fmtMs(ms) {
    const n = Number(ms);
    if (!Number.isFinite(n) || n < 0) return "–";
    return n < 1000 ? `${Math.round(n)} ms` : `${(n / 1000).toFixed(1).replace(".", ",")} s`;
  }

  function render(data) {
    if (!refs || !data) return;
    const b = data.budget || {};
    const rt = data.runtime || {};
    const r = data.routing || {};
    const w = data.tokens_7d || {};

    clear(refs.kpis);
    const ratioTotal = (r.local_count || 0) + (r.cloud_count || 0);
    const localPct = ratioTotal ? Math.round(((r.local_count || 0) / ratioTotal) * 100) : 100;
    refs.kpis.append(
      h("div", { class: "sp-card" }, [
        h("div", { class: "sp-row between" }, [
          h("span", { text: "Tagesbudget" }),
          P.badge(`${b.spent_pct ?? 0}%`, (b.spent_pct || 0) >= 80 ? "warn" : "on"),
        ]),
        h("div", { class: "sp-mono sp-small", text: `${fmtUsd(b.spent_today_usd)} / ${fmtUsd(b.daily_limit_usd)}` }),
      ]),
      h("div", { class: "sp-card" }, [
        h("div", { class: "sp-row between" }, [
          h("span", { text: "Lokal vs. Cloud (letzte 25)" }),
          P.badge(`${localPct}% lokal`, localPct >= 70 ? "on" : "warn"),
        ]),
        h("div", { class: "sp-mono sp-small", text: `Lokal: ${r.local_count ?? 0} · Cloud: ${r.cloud_count ?? 0} · Primär: ${r.primary_model || "–"}` }),
      ]),
      h("div", { class: "sp-card" }, [
        h("div", { class: "sp-row between" }, [
          h("span", { text: "Laufzeit & Aufgaben" }),
          P.badge(`${rt.active_tasks ?? 0} aktiv`, "cyan"),
        ]),
        h("div", { class: "sp-mono sp-small", text: `WS: ${rt.ws_port || "–"} · Dashboard: ${rt.dashboard_port || "–"} · RAM frei: ${rt.ram_free_gb ?? "–"} / ${rt.ram_total_gb ?? "–"} GB` }),
      ])
    );

    clear(refs.usage);
    const byProvider = w.by_provider || w.providers || {};
    const entries = Object.entries(byProvider);
    if (!entries.length) {
      refs.usage.appendChild(h("li", { class: "sp-empty", text: "Noch keine Token-Nutzung in den letzten 7 Tagen." }));
    } else {
      for (const [prov, info] of entries) {
        const inp = info?.input_tokens ?? info?.input ?? 0;
        const out = info?.output_tokens ?? info?.output ?? 0;
        const cost = info?.cost_usd ?? info?.usd ?? 0;
        refs.usage.appendChild(h("li", { class: "sp-card" }, [
          h("div", { class: "sp-row between" }, [
            h("span", { text: prov }),
            h("span", { class: "sp-mono", text: fmtUsd(cost) }),
          ]),
          h("div", { class: "sp-muted sp-small sp-mono", text: `In: ${inp} · Out: ${out}` }),
        ]));
      }
    }

    clear(refs.routes);
    const recent = Array.isArray(r.recent) ? r.recent : [];
    if (!recent.length) {
      refs.routes.appendChild(h("li", { class: "sp-empty", text: "Noch keine Routen seit dem Start." }));
    } else {
      for (const t of recent) {
        refs.routes.appendChild(h("li", { class: "sp-card" }, [
          h("div", { class: "sp-row between" }, [
            h("span", { class: "sp-mono", text: `${t.at || "–"} · ${t.intent || "chat"}` }),
            h("span", { class: "sp-mono", text: fmtMs(t.ms) }),
          ]),
          h("div", { class: "sp-row between" }, [
            h("span", { text: t.model || "kein Modell" }),
            P.badge(t.where === "cloud" ? "Cloud" : "lokal", t.where === "cloud" ? "warn" : "on"),
          ]),
        ]));
      }
    }
  }

  P.register("observability", {
    title: "Observability",
    subtitle: "Echte Laufzeit-, Modell-, Token- und Budgetdaten",
    messages: ["observability_info", "message"],
    open(ctx) {
      const kpis = h("div", { class: "sp-list" }, [h("div", { class: "sp-empty", text: "Lade …" })]);
      const usage = h("ul", { class: "sp-list" });
      const routes = h("ul", { class: "sp-list" });
      refs = { kpis, usage, routes };
      ctx.body.append(
        P.section("Überblick", [
          h("div", { class: "sp-row" }, [
            h("button", { class: "sp-btn", type: "button", text: "Aktualisieren", on: { click: () => ctx.send({ type: "observability_get" }) } }),
          ]),
          kpis,
        ]),
        P.section("Modelle & Verbrauch (7 Tage)", [usage]),
        P.section("Letzte Routen & Latenzen", [routes])
      );
      ctx.send({ type: "observability_get" });
      timer = setInterval(() => {
        if (ctx.isOpen("observability")) ctx.send({ type: "observability_get" });
      }, 10000);
    },
    close() {
      refs = null;
      if (timer) {
        clearInterval(timer);
        timer = null;
      }
    },
    onMessage(data, ctx) {
      if (!refs) return;
      if (data.type === "observability_info") {
        render(data);
      } else if (data.type === "message" && data.role === "trinity") {
        ctx.send({ type: "observability_get" });
      }
    },
  });
})();
