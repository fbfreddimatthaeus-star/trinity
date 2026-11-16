"use strict";

// Vorschlag a (2026-11-16, Zieldatei 21.2 „History/Traces“): je Antwort Modell, Entscheid der Datenschleuse und Dauer.
// Ohne Inhalte — weder Frage noch Antwort stehen im Trace. Das Backend hält die letzten 50 nur im Speicher
// (traces_get -> traces_info). Kommt bei offenem Panel eine Antwort Trinitys, holt es die Liste neu — der Trace steht
// dann schon fest, eine eigene Broadcast-Art braucht es nicht. Abschaltbar mit ui.answer_traces.
(() => {
  const P = window.TrinityPanels;
  if (!P) return;
  const { h, clear } = P;
  let list = null;

  function duration(ms) {
    const n = Number(ms);
    if (!Number.isFinite(n) || n < 0) return "–";
    return n < 1000 ? `${Math.round(n)} ms` : `${(n / 1000).toFixed(1).replace(".", ",")} s`;
  }

  function row(t) {
    const cloud = t.where === "cloud";
    return h("li", { class: "sp-card", attrs: { "data-trace": String(t.turn_id || "") } }, [
      h("div", { class: "sp-row between" }, [
        h("span", { class: "sp-mono", text: `${t.at || "–"} · ${t.intent || "chat"}` }),
        h("span", { class: "sp-mono", text: duration(t.ms) }),
      ]),
      h("div", { class: "sp-row between" }, [
        h("span", { text: t.model || "kein Modell" }),
        P.badge(cloud ? "Cloud" : t.where === "lokal" ? "lokal" : "ohne Modell", cloud ? "warn" : "on"),
      ]),
      h("div", { class: "sp-muted sp-small", text: `Datenschleuse: ${t.gate || "–"}` }),
    ]);
  }

  function fill(items) {
    if (!list) return;
    clear(list);
    for (const t of items) list.appendChild(row(t));
    if (!items.length) list.appendChild(h("li", { class: "sp-empty", text: "Noch keine Antwort seit dem Start." }));
  }

  P.register("traces", {
    title: "Antwort-Traces",
    subtitle: "Modell, Datenschleuse und Dauer — ohne Inhalte, nur im Speicher",
    messages: ["traces_info", "message"],
    open(ctx) {
      list = h("ul", { class: "sp-list" }, [h("li", { class: "sp-empty", text: "Lade …" })]);
      ctx.body.append(
        P.section("Letzte Antworten", [
          h("div", { class: "sp-row" }, [
            h("button", { class: "sp-btn", type: "button", text: "Aktualisieren", on: { click: () => ctx.send({ type: "traces_get" }) } }),
          ]),
          list,
        ])
      );
      ctx.send({ type: "traces_get" });
    },
    close() {
      list = null;
    },
    onMessage(data, ctx) {
      if (!list) return;
      if (data.type === "traces_info") {
        fill(Array.isArray(data.items) ? data.items : []);
        if (data.enabled === false) {
          clear(list);
          list.appendChild(h("li", { class: "sp-empty", text: "Ausgeschaltet (ui.answer_traces)." }));
        }
      } else if (data.type === "message" && data.role === "trinity") {
        ctx.send({ type: "traces_get" });
      }
    },
  });
})();
