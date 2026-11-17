"use strict";

// Panel „Schlaf“ (Zieldatei 11.6, 2026-11-10): Tageszyklus arbeiten / Standby / schlafen.
//
// - Kopfzeile (auch bei geschlossenem Panel): „Standby“ bzw. „Schläft“, solange Trinity nicht arbeitet (cycle_state).
// - Panel: Zustand, letzter Herzschlag mit allen Prüfungen, „Jetzt schlafen“, Bericht der letzten Nacht — jede
//   Korrektur an den Fakten einzeln zurücknehmbar (sleep_undo), eigene Fehler, Einschätzungen (keine Fakten).
// Alles per createElement/textContent (siehe panels.test.js), nie innerHTML.
(() => {
  const P = window.TrinityPanels;
  if (!P) return;
  const { h, clear } = P;

  const CHECK_LABEL = { ollama: "Modell-Dienst", vault: "Gedächtnis-Ordner", disk: "Speicherplatz", ram: "Arbeitsspeicher",
    settings: "Einstellungen", keystore: "Schlüsselspeicher", wallet: "Wallet-Netz" };
  const KIND_LABEL = { dedupe: "doppelt, entfernt", remove: "entfernt", replace: "ersetzt" };
  let refs = null;
  let info = null;

  function badge(data) {
    const el = document.getElementById("stat-cycle");
    if (!el) return;
    const show = data && data.enabled !== false && data.state && data.state !== "work";
    el.hidden = !show;
    const value = document.getElementById("stat-cycle-value");
    if (value && show) value.textContent = data.state === "sleep" ? "schläft" : "Standby";
  }

  function render(ctx) {
    if (!refs) return;
    clear(refs.body);
    if (!info) {
      refs.body.appendChild(h("div", { class: "sp-empty", text: "Lade …" }));
      return;
    }
    const beat = info.heartbeat || {};
    const checks = Object.entries(beat.checks || {}).map(([name, ok]) =>
      h("li", { class: "sp-small", text: `${ok ? "✓" : "✗"} ${CHECK_LABEL[name] || name}` }));
    refs.body.appendChild(P.section("Zustand", [
      h("div", { text: `Trinity ${info.label}${info.enabled === false ? " (Tageszyklus aus)" : ""}` }),
      h("div", { class: "sp-muted sp-small", text: "Nach 15 Minuten ohne Nutzung: Standby (Modelle entladen, Herzschlag alle 15 Minuten). Schlafen höchstens einmal am Tag: nachts 2–5 Uhr nach 30 Minuten Ruhe, sonst nach 3 Stunden. Jede Eingabe weckt sie." }),
      beat.at ? h("div", { class: "sp-small", text: `Letzter Herzschlag ${String(beat.at).slice(11, 16)} Uhr` }) : null,
      checks.length ? h("ul", { class: "sp-list" }, checks) : null,
      h("button", { class: "sp-btn", type: "button", text: "Jetzt schlafen", on: { click: () => ctx.send({ type: "sleep_now" }) } }),
    ]));
    const report = info.report || {};
    if (!report.date) {
      refs.body.appendChild(P.section("Letzte Nacht", [h("div", { class: "sp-empty", text: "Trinity hat noch nicht geschlafen." })]));
      return;
    }
    const changes = (report.changes || []).map((c) => h("div", { class: "sp-row between" }, [
      h("div", { class: "sp-grow sp-small", text: `„${c.old}“ — ${KIND_LABEL[c.kind] || c.kind}${c.new ? ` durch „${c.new}“` : ""}${c.evidence ? ` (Beleg: „${c.evidence}“)` : ""}` }),
      c.undone ? h("span", { class: "sp-muted sp-small", text: c.changed_in_explorer ? "im Memory Explorer geändert" : "zurückgenommen" })
        : h("button", { class: "sp-btn", type: "button", text: "Rückgängig", on: { click: () => ctx.send({ type: "sleep_undo", id: c.id }) } }),
    ]));
    const mistakes = (report.mistakes || []).map((m) => h("li", { class: "sp-small", text: `„${m.question}“ — ${m.why}${m.correction ? `: „${m.correction}“` : ""}` }));
    const conclusions = (report.conclusions || []).map((c) => h("li", { class: "sp-small", text: `EINSCHÄTZUNG: ${c.text}` }));
    refs.body.appendChild(P.section(`Letzte Nacht (${report.date})${report.aborted ? " — geweckt" : ""}`, [
      h("div", { class: "sp-card-title", text: "Korrekturen an den Fakten" }),
      changes.length ? h("div", { class: "sp-list" }, changes) : h("div", { class: "sp-muted sp-small", text: "keine" }),
      h("div", { class: "sp-card-title", text: "Wo ich danebenlag" }),
      mistakes.length ? h("ul", { class: "sp-list" }, mistakes) : h("div", { class: "sp-muted sp-small", text: "nichts gefunden" }),
      h("div", { class: "sp-card-title", text: "Einschätzungen (keine Fakten)" }),
      conclusions.length ? h("ul", { class: "sp-list" }, conclusions) : h("div", { class: "sp-muted sp-small", text: "keine" }),
      h("div", { class: "sp-muted sp-small", text: `Ganzer Bericht im Gedächtnis-Ordner: ${report.path || "Schlaf/"}` }),
    ]));
  }

  P.register("sleep", {
    title: "Schlaf",
    subtitle: "Arbeiten, Standby mit Herzschlag, schlafen — Fakten prüfen und korrigieren",
    messages: ["cycle_state", "sleep_result"],
    onConnected(ctx) {
      ctx.send({ type: "cycle_get" });       // die Anzeige in der Kopfzeile gilt auch bei geschlossenem Panel
    },
    open(ctx) {
      refs = { body: h("div"), status: h("div", { class: "sp-status", attrs: { "aria-live": "polite" } }) };
      ctx.body.append(refs.status, refs.body);
      render(ctx);
      ctx.send({ type: "cycle_get" });
    },
    close() {
      refs = null;
    },
    onMessage(data, ctx) {
      if (data.type === "cycle_state") {
        info = data;
        badge(data);
        if (ctx.isOpen("sleep")) render(ctx);
      } else if (data.type === "sleep_result" && refs) {
        P.status(refs.status, data.message || "", data.ok ? "ok" : "err");
      }
    },
  });
})();
