"use strict";

// Systemzustand (Zieldatei 46.7, Produktreife Schritt 5e, PROTOTYP hinter ui.navigation_v2): nur lesend.
// Das Backend prüft (backend/services/health.py, health_get -> health_info), das Panel zeigt Stufe, Zeitpunkt,
// Ursache, betroffene Funktion und nächsten Schritt. Kein Knopf repariert, löscht oder verbindet etwas.
(function (root, factory) {
  // Browser: window.TrinityHealthView; Node: require() für electron/test/panel-health.test.js
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.TrinityHealthView = factory();
})(typeof self !== "undefined" ? self : this, () => {
  const LEVELS = ["critical", "warning", "unknown", "info", "ok"];
  const BADGE = { critical: "err", warning: "warn", unknown: "off", info: "off", ok: "ok" };

  // „nie geprüft“ statt eines erfundenen Zeitpunkts
  function checkedText(iso) {
    const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}:\d{2})/.exec(String(iso || ""));
    return m ? `geprüft ${m[3]}.${m[2]}. ${m[4]}` : "nie geprüft";
  }

  function summary(counts) {
    const c = counts || {};
    const names = { critical: "kritisch", warning: "Warnung", unknown: "unbekannt", info: "Information", ok: "in Ordnung" };
    return LEVELS.filter((l) => c[l] > 0).map((l) => `${c[l]} ${names[l]}`).join(" · ");
  }

  return { LEVELS, BADGE, checkedText, summary };
});

(() => {
  if (typeof window === "undefined") return;
  const P = window.TrinityPanels;
  const V = window.TrinityHealthView;
  if (!P || !V) return;
  const { h, clear } = P;
  let list = null;
  let head = null;

  function card(item) {
    return h("li", { class: "sp-card", attrs: { "data-health": item.key } }, [
      h("div", { class: "sp-row between" }, [
        h("strong", { text: item.label || item.key }),
        P.badge(item.level_label || item.level, V.BADGE[item.level] || "off"),
      ]),
      item.value ? h("div", { class: "sp-mono", text: item.value }) : null,
      h("div", { class: "sp-muted sp-small", text: V.checkedText(item.checked_at) }),
      item.cause ? h("div", { class: "sp-small", text: `Ursache: ${item.cause}` }) : null,
      item.affects ? h("div", { class: "sp-small", text: `Betrifft: ${item.affects}` }) : null,
      item.next_step ? h("div", { class: "sp-small", text: `Nächster Schritt: ${item.next_step}` }) : null,
    ]);
  }

  P.register("health", {
    title: "Systemzustand",
    subtitle: "PROTOTYP · nur lesend, Unbekanntes gilt nie als in Ordnung",
    messages: ["health_info"],
    open(ctx) {
      list = h("ul", { class: "sp-list" }, [h("li", { class: "sp-empty", text: "Prüfe …" })]);
      head = h("div", { class: "sp-muted sp-small", text: "" });
      ctx.body.append(
        P.section("Überblick", [
          head,
          h("div", { class: "sp-row" }, [
            h("button", { class: "sp-btn", type: "button", text: "Neu prüfen", on: { click: () => ctx.send({ type: "health_get" }) } }),
          ]),
        ]),
        P.section("Prüfpunkte", [list]),
      );
      ctx.send({ type: "health_get" });
    },
    close() {
      list = null;
      head = null;
    },
    onMessage(data) {
      if (!list || data.type !== "health_info") return;
      clear(list);
      for (const item of data.items || []) list.appendChild(card(item));
      if (!list.childElementCount) list.appendChild(h("li", { class: "sp-empty", text: "Keine Prüfpunkte." }));
      head.textContent = `${V.summary(data.counts) || "–"} · ${V.checkedText(data.checked_at)}`;
    },
  });
})();
