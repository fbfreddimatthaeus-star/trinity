"use strict";

// Erweiterungen-Panel (2026-11-07, Zieldatei v5.2 Abschnitt 5, 1.0-Kriterium 1).
//
// - Liste aller Erweiterungen aus extensions/<id>/ (WS `extensions_get` -> `extensions_info`):
//   Name, Typ, Version, Herkunft, Status (aktiv / aus / geändert / ruht / bitte wählen / ungültig / defekt) mit Grund.
// - Mitgelieferte Module (modules/, Schritt 4c) lassen sich nur abschalten, nie löschen; „defekt“ heißt: passt nicht
//   zum signierten Index und wird nie geladen. Im Entwicklungsstand ohne Signatur steht „unsigniert (Entwicklung)“.
// - Belegt ein anderes Modul denselben Platz (Resolver, ADR 0005), heißt der Knopf „Stattdessen verwenden …“;
//   die Rückfrage nennt, wer dann ruht (`displaces`), erst dann geht `choose: true` mit.
// - Vor dem Aktivieren sieht der Nutzer Beschreibung, Rechte, Daten- und Netzwerkzugriffe und Abhängigkeiten
//   (Regel ④); „Aktivieren …“ schickt den gezeigten Fingerabdruck mit, die Rückfrage stellt der Server mit Nonce
//   (Marketplace 4b) — das Backend aktiviert nur genau diesen Stand (`extension_activate`). Dazu Deaktivieren,
//   Löschen (Papierkorb, auf Wunsch mit Daten), Vorversion wiederherstellen und Pakete aus extensions/.inbox installieren.
// - Farben eines Theme-Moduls wendet seit Marketplace 5a appearance.js in allen Fenstern an (`appearance.theme`, vom
//   Module Manager geschrieben), nicht mehr dieses Skript.
(() => {
  const P = window.TrinityPanels;
  if (!P) return;
  const { h, clear } = P;

  const STATUS = {
    active: ["aktiv", "on"],
    off: ["aus", "off"],
    changed: ["geändert — neu freigeben", "warn"],
    missing_dependency: ["wartet auf Abhängigkeit", "warn"],
    blocked: ["ruht", "warn"],
    needs_decision: ["bitte wählen", "warn"],
    invalid: ["ungültig", "err"],
    broken: ["defekt", "err"],
  };
  const UNUSABLE = ["invalid", "broken"];
  // Marketplace Schritt 4a (ADR 0005): der Resolver schaltet nie still ab — wer wirkt, entscheidet der Nutzer
  const LIVE = ["active", "needs_decision"];

  let refs = null;
  let last = null;

  function line(label, values) {
    const text = values && values.length ? values.join(", ") : "keine";
    return h("div", { class: "sp-muted sp-small" }, [`${label}: `, h("span", { text })]);
  }

  function card(item, ctx) {
    const [statusText, statusKind] = STATUS[item.status] || [item.status, ""];
    const body = [
      h("div", { class: "sp-row between" }, [
        h("div", { class: "sp-card-title sp-grow", text: `${item.name} ${item.version}` }),
        P.badge(item.type_label, "cyan"),
        P.badge(statusText, statusKind),
      ]),
      h("div", { class: "sp-small", text: item.description }),
      line("Herkunft", [item.origin]),
      line("Rechte", (item.permissions || []).map((p) => p.text)),
      line("Datenzugriffe", item.data_access),
      line("Netzwerk", item.network),
      item.depends && item.depends.length ? line("Braucht", item.depends) : null,
      // Security-Review 2026-11-07: vor dem Aktivieren den wirksamen Inhalt zeigen, nicht nur die Rechte
      item.content && item.content.length ? h("div", { class: "sp-pre", text: item.content.join("\n") }) : null,
    ];
    if (item.errors && item.errors.length) {
      body.push(h("ul", { class: "sp-list sp-small" }, item.errors.map((e) => h("li", { class: "sp-status err", text: `• ${e}` }))));
    }
    if (item.reason) body.push(h("div", { class: "sp-status warn", text: item.reason }));
    if (item.unsigned) body.push(h("div", { class: "sp-status warn", text: "unsigniert (Entwicklung)" }));

    const displaces = Array.isArray(item.displaces) ? item.displaces : [];
    const send = (payload) => () => ctx.send(payload);
    const buttons = [];
    const live = LIVE.includes(item.status);
    if (live || item.status === "blocked") {
      buttons.push(h("button", { class: "sp-btn", type: "button", text: "Deaktivieren", on: { click: send({ type: "extension_deactivate", id: item.id }) } }));
    }
    // Marketplace Schritt 4b: jede Rückfrage (Rechte, wer ruht, Vorversion, Daten) stellt der Server mit Nonce
    // (confirm_offer) — choose nur, wenn das Panel einen anderen Halter zeigt; der Server nennt ihn in der Rückfrage
    if (!UNUSABLE.includes(item.status) && (!live || displaces.length)) {
      const label = displaces.length ? "Stattdessen verwenden …" : "Aktivieren …";
      buttons.push(h("button", { class: "sp-btn primary", type: "button", text: label,
        on: { click: send({ type: "extension_activate", id: item.id, fingerprint: item.fingerprint, choose: displaces.length > 0 }) } }));
    }
    // Marketplace Schritt 6 (§11.1): ein Update eines freigegebenen Moduls wartet, die alte Version läuft weiter;
    // die Rückfrage mit Rechte-Unterschied stellt der Server, choose nur, wenn das Update einen anderen Halter ablöst
    const update = item.update;
    if (update) {
      const updateDisplaces = Array.isArray(update.displaces) ? update.displaces : [];
      body.push(line(`Update ${update.version} bereit, Rechte`, (update.permissions || []).map((p) => p.text)));
      buttons.push(h("button", { class: "sp-btn primary", type: "button", text: `Update auf ${update.version} übernehmen …`,
        on: { click: send({ type: "extension_activate", id: item.id, fingerprint: update.fingerprint, choose: updateDisplaces.length > 0 }) } }));
    }
    if (item.previous) {
      buttons.push(h("button", { class: "sp-btn", type: "button", text: `Vorversion ${item.previous} wiederherstellen …`, on: { click: send({ type: "extension_rollback", id: item.id }) } }));
    }
    if (!item.bundled) {
      buttons.push(h("button", { class: "sp-btn danger", type: "button", text: "Löschen …", on: { click: send({ type: "extension_delete", id: item.id }) } }));
    }
    if (!item.bundled && item.data && item.data.files) {
      buttons.push(h("button", { class: "sp-btn danger", type: "button", text: "Löschen mit Daten …", on: { click: send({ type: "extension_delete", id: item.id, with_data: true }) } }));
    }
    body.push(h("div", { class: "sp-row" }, buttons));
    return h("div", { class: "sp-card" }, body);
  }

  function packageRow(name, ctx) {
    return h("div", { class: "sp-row between" }, [
      h("div", { class: "sp-grow sp-small", text: name }),
      h("button", { class: "sp-btn primary", type: "button", text: "Prüfen und installieren …", on: { click: () => ctx.send({ type: "extension_install", file: name }) } }),
    ]);
  }

  function render(ctx) {
    if (!refs || !last) return;
    clear(refs.list);
    if (!last.enabled) {
      refs.list.appendChild(h("div", { class: "sp-empty", text: "Erweiterungen sind abgeschaltet (Settings → Erweiterungen)." }));
      return;
    }
    if (!last.items.length) {
      refs.list.appendChild(h("div", { class: "sp-empty", text: "Noch keine Erweiterungen." }));
    }
    for (const item of last.items) refs.list.appendChild(card(item, ctx));
    clear(refs.inbox);
    refs.inbox.appendChild(last.packages.length
      ? h("div", { class: "sp-list" }, last.packages.map((name) => packageRow(name, ctx)))
      : h("div", { class: "sp-empty", text: "Keine Pakete im Eingang." }));
    refs.folder.textContent = `Ordner: ${last.folder} — je Erweiterung ein Unterordner mit manifest.json; neue Pakete (<id>-<version>.zip) in den Unterordner .inbox legen.`;
  }

  P.register("extensions", {
    title: "Erweiterungen",
    subtitle: "Aussehen, Verhalten, Skills",
    messages: ["extensions_info", "extension_result", "confirm_cancelled"],
    onConnected(ctx) {
      ctx.send({ type: "extensions_get" });
    },
    open(ctx) {
      refs = { list: h("div", { class: "sp-list" }), status: h("div", { class: "sp-status" }), folder: h("div", { class: "sp-muted sp-small" }), inbox: h("div") };
      ctx.body.appendChild(P.section("Installiert", [refs.status, refs.list]));
      ctx.body.appendChild(P.section("Pakete im Eingang", [refs.inbox]));
      ctx.body.appendChild(P.section("Hinweis", [
        h("div", { class: "sp-muted sp-small", text: "Erweiterungen ändern nur Farben, einen Stil-Hinweis für lokale Antworten oder antworten auf Stichwörter. Eigener Code, Netz- und Datenzugriffe sind nicht möglich. Geänderte Erweiterungen sind aus, bis du sie neu freigibst." }),
        refs.folder,
      ]));
      ctx.send({ type: "extensions_get" });
    },
    close() {
      refs = null;
    },
    onMessage(data, ctx) {
      if (data.type === "extensions_info") {
        last = { enabled: !!data.enabled, items: Array.isArray(data.items) ? data.items : [], folder: String(data.folder || ""),
          packages: Array.isArray(data.packages) ? data.packages.filter((n) => typeof n === "string") : [] };
        window.TrinityLayout?.apply(document, data.layout || {});    // D.6 Stufe 2: Layout an festen Stellen
        render(ctx);
      } else if (data.type === "extension_result" && refs) {
        P.status(refs.status, data.message || "", data.ok ? "ok" : "err");
      } else if (data.type === "confirm_cancelled" && String(data.action || "").startsWith("extension_") && refs) {
        P.status(refs.status, "Abgebrochen.", "");
      }
    },
  });
})();
