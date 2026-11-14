"use strict";

// Anhang D.8 (D.10 Schritt 4b): „Entdecken“ — wiederholbare Kacheln. Jede startet eine kurze geführte Demo nur auf
// Klick (Regel ④). Fehlt eine Voraussetzung, steht dort „Geht, sobald …“ statt eines Knopfes. Texte kommen fest aus
// backend/services/discover.py; die Demo selbst zeigt die Untertitel-Leiste der Kurztour (tour-view.js).
(() => {
  const P = window.TrinityPanels;
  if (!P) return;
  const { h, clear } = P;
  let list = null;

  function tile(ctx, t) {
    const status = h("div", { class: "sp-status" });
    const action = t.available && t.demo
      ? h("button", {
        class: "sp-btn primary", type: "button", text: t.id === "kurztour" ? "Starten" : "Zeig's mir",
        on: { click: () => { P.status(status, "Startet …"); ctx.send({ type: "discover_start", id: t.id }); } },
      })
      : null;
    return h("div", { class: "sp-card", attrs: { "data-tile": t.id } }, [
      h("span", { class: "sp-card-title", text: t.title }),
      h("div", { class: "sp-muted sp-small", text: t.text }),
      t.available ? null : h("div", { class: "sp-small", text: t.missing || "Geht hier gerade nicht." }),
      action,
      status,
    ]);
  }

  P.register("discover", {
    title: "Entdecken",
    subtitle: "Kurze Vorführungen — nur, wenn du willst",
    messages: ["discover_info", "discover_started"],
    open(ctx) {
      list = h("div", { class: "sp-list" }, [h("div", { class: "sp-empty", text: "Lade …" })]);
      ctx.body.append(P.section("Was Trinity kann", [list]));
      ctx.send({ type: "discover_get" });
    },
    close() {
      list = null;
    },
    onMessage(data, ctx) {
      if (data.type === "discover_info" && list) {
        clear(list);
        for (const t of Array.isArray(data.tiles) ? data.tiles : []) list.appendChild(tile(ctx, t));
      }
      if (data.type === "discover_started" && list) {
        const card = list.querySelector(`[data-tile="${String(data.id).replace(/[^a-z]/g, "")}"] .sp-status`);
        if (card) P.status(card, data.ok ? "Läuft — unten stehen die Untertitel." : "Gerade läuft schon eine Vorführung.", data.ok ? "ok" : "err");
      }
    },
  });
})();
