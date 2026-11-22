"use strict";

// Panel „Zusammenhänge“ (Zieldatei 36.3, PROTOTYP 2026-11-22): Navigationsschicht über Ziele, Entscheidungen und
// Lernziele — nur aus Quellen, die im Panel „Zeitleiste“ freigegeben sind, nur im Kontext Personal.
// Jede Beziehung nennt ihre Datei. Keine Schlussfolgerungen, nichts gespeichert, kein 3D-Graph (Zieldatei 4.2):
// eine Liste, durch die man von Eintrag zu Eintrag geht.
// Alles per createElement/textContent (siehe panels.test.js), nie innerHTML.
(() => {
  const P = window.TrinityPanels;
  if (!P) return;
  const { h, clear } = P;

  const TYPES = [["ziel", "Ziele"], ["entscheidung", "Entscheidungen"], ["lernen", "Lernziele"],
    ["bereich", "Bereiche"], ["notiz", "Notizen und Verweise"]];
  const SOURCES = { goals: "Ziele", decisions: "Entscheidungen", learning: "Lernziele" };
  const KINDS = { struktur: "steht in der Datei", verweis: "Link in der Datei" };
  let refs = null;
  let info = null;
  let selected = "";

  function nodeButton(ctx, node, text) {
    return h("button", { class: "sp-btn", type: "button", text: text || node.label,
      on: { click: () => { selected = node.id; render(ctx); } } });
  }

  function edgeRow(ctx, other, prefix, e) {
    return h("div", { class: "sp-row between" }, [
      h("div", { class: "sp-grow sp-small" }, [
        h("div", { text: `${prefix}${e.relation}` }),
        h("div", { class: "sp-muted", text: `Grundlage: ${e.basis} (${KINDS[e.kind] || e.kind})` }),
      ]),
      other ? nodeButton(ctx, other) : h("span", { class: "sp-muted", text: "nicht angezeigt" }),
    ]);
  }

  function renderNode(ctx, byId) {
    const node = byId[selected];
    const edges = info.edges || [];
    const out = edges.filter((e) => e.from === node.id);
    const inc = edges.filter((e) => e.to === node.id);
    return P.section(node.label, [
      h("div", { class: "sp-muted sp-small", text: [node.detail, node.path ? `Datei: ${node.path}` : ""].filter(Boolean).join(" · ") }),
      out.length || inc.length ? h("div", { class: "sp-list" }, [
        ...out.map((e) => edgeRow(ctx, byId[e.to], "", e)),
        ...inc.map((e) => edgeRow(ctx, byId[e.from], "← ", e)),
      ]) : h("div", { class: "sp-empty", text: "Keine Beziehungen in den freigegebenen Quellen." }),
      h("button", { class: "sp-btn", type: "button", text: "Zur Übersicht", on: { click: () => { selected = ""; render(ctx); } } }),
    ]);
  }

  function renderOverview(ctx) {
    const nodes = info.nodes || [];
    const count = {};
    for (const e of info.edges || []) {
      count[e.from] = (count[e.from] || 0) + 1;
      count[e.to] = (count[e.to] || 0) + 1;
    }
    const parts = TYPES.map(([type, title]) => {
      const list = nodes.filter((n) => n.type === type);
      if (!list.length) return null;
      return P.section(`${title} (${list.length})`, [h("div", { class: "sp-list" }, list.map((n) =>
        nodeButton(ctx, n, `${n.label} · ${count[n.id] || 0} Beziehungen`)))]);
    }).filter(Boolean);
    return parts.length ? parts : [P.section("Einträge", [h("div", { class: "sp-empty", text: "Noch keine Einträge." })])];
  }

  function render(ctx) {
    if (!refs) return;
    clear(refs.body);
    if (!info) {
      refs.body.appendChild(h("div", { class: "sp-empty", text: "Lade …" }));
      return;
    }
    if (!info.ok) {
      refs.body.appendChild(h("div", { class: "sp-empty", text: info.message || "Nicht verfügbar." }));
      return;
    }
    const released = Object.keys(SOURCES).filter((k) => (info.sources || {})[k]).map((k) => SOURCES[k]);
    // Kopf als Karte wie in den anderen Panels (Befund Oberfläche 2026-11-22: stand ungerahmt im Panel)
    refs.body.appendChild(P.section("Quellen", [
      h("div", { class: "sp-muted sp-small", text: info.note || "" }),
      h("div", { class: "sp-muted sp-small", text: `Freigegeben: ${released.join(", ") || "keine"}` }),
      info.truncated ? h("div", { class: "sp-muted sp-small", text: `Gekürzt: gezeigt werden ${(info.nodes || []).length} Einträge.` }) : null,
      h("button", { class: "sp-btn", type: "button", text: "Neu berechnen", on: { click: () => ctx.send({ type: "graph_get" }) } }),
    ]));
    const byId = {};
    for (const n of info.nodes || []) byId[n.id] = n;
    if (selected && !byId[selected]) selected = "";
    for (const part of selected ? [renderNode(ctx, byId)] : renderOverview(ctx)) refs.body.appendChild(part);
  }

  P.register("graph", {
    title: "Zusammenhänge",
    subtitle: "Wie Ziele, Entscheidungen und Lernziele zusammenhängen — nur aus deinen Dateien",
    messages: ["graph_info"],
    open(ctx) {
      refs = { body: h("div") };
      ctx.body.append(refs.body);
      render(ctx);
      ctx.send({ type: "graph_get" });
    },
    close() {
      refs = null;
      selected = "";
    },
    onMessage(data, ctx) {
      info = data;
      if (ctx.isOpen("graph")) render(ctx);
    },
  });
})();
