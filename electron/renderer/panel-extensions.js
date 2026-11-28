"use strict";

// Erweiterungen-Panel (2026-11-07, Zieldatei v5.2 Abschnitt 5, 1.0-Kriterium 1).
//
// - Liste aller Erweiterungen aus extensions/<id>/ (WS `extensions_get` -> `extensions_info`):
//   Name, Typ, Version, Herkunft, Status (aktiv / aus / geändert / ruht / bitte wählen / ungültig) mit Grund.
// - Belegt ein anderes Modul denselben Platz (Resolver, ADR 0005), heißt der Knopf „Stattdessen verwenden …“;
//   die Rückfrage nennt, wer dann ruht (`displaces`), erst dann geht `choose: true` mit.
// - Vor dem Aktivieren sieht der Nutzer Beschreibung, Rechte, Daten- und Netzwerkzugriffe und Abhängigkeiten
//   (Regel ④); „Ja, aktivieren“ schickt den gezeigten Fingerabdruck mit — das Backend aktiviert nur genau diesen
//   Stand (`extension_activate`). Dazu Deaktivieren und Löschen (Papierkorb).
// - Die Farben einer aktiven Aussehen-Erweiterung wendet dieses Skript an, auch wenn das Panel zu ist
//   (`theme_vars`, nur erlaubte Variablen und Hex-Farben — das Backend prüft dasselbe).
(() => {
  const P = window.TrinityPanels;
  if (!P) return;
  const { h, clear } = P;

  const THEME_VARS = ["--bg", "--surface", "--surface-2", "--border", "--text", "--text-muted", "--accent", "--active"];
  const HEX_COLOR = /^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$/;
  const STATUS = {
    active: ["aktiv", "on"],
    off: ["aus", "off"],
    changed: ["geändert — neu freigeben", "warn"],
    missing_dependency: ["wartet auf Abhängigkeit", "warn"],
    blocked: ["ruht", "warn"],
    needs_decision: ["bitte wählen", "warn"],
    invalid: ["ungültig", "err"],
  };
  // Marketplace Schritt 4a (ADR 0005): der Resolver schaltet nie still ab — wer wirkt, entscheidet der Nutzer
  const LIVE = ["active", "needs_decision"];

  let refs = null;
  let last = null;
  let confirming = null; // id der Erweiterung, deren Aktivierung gerade bestätigt wird

  function applyTheme(vars) {
    // die Farbvariablen hängen an #panel (index.html), nicht an :root — dort überschreiben
    const root = document.getElementById("panel") || document.documentElement;
    for (const name of THEME_VARS) {
      const value = vars && vars[name];
      if (typeof value === "string" && HEX_COLOR.test(value)) root.style.setProperty(name, value);
      else root.style.removeProperty(name);
    }
  }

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

    const displaces = Array.isArray(item.displaces) ? item.displaces : [];
    const buttons = [];
    if (confirming === item.id) {
      const rest = displaces.length ? ` Dann ruhen: ${displaces.join(", ")} — sie bleiben freigegeben.` : "";
      body.push(h("div", { class: "sp-status", text: `„${item.name}“ mit diesen Rechten aktivieren?${rest}` }));
      buttons.push(h("button", {
        class: "sp-btn primary", type: "button", text: displaces.length ? "Stattdessen verwenden" : "Ja, aktivieren",
        on: { click: () => {
          confirming = null;
          // choose nur, wenn der Nutzer gerade gesehen hat, wer ruht
          ctx.send({ type: "extension_activate", id: item.id, fingerprint: item.fingerprint, choose: displaces.length > 0 });
        } },
      }));
      buttons.push(h("button", { class: "sp-btn", type: "button", text: "Abbrechen", on: { click: () => { confirming = null; render(ctx); } } }));
    } else {
      const live = LIVE.includes(item.status);
      if (live || item.status === "blocked") {
        buttons.push(h("button", { class: "sp-btn", type: "button", text: "Deaktivieren", on: { click: () => ctx.send({ type: "extension_deactivate", id: item.id }) } }));
      }
      if (item.status !== "invalid" && (!live || displaces.length)) {
        const label = displaces.length ? "Stattdessen verwenden …" : "Aktivieren …";
        buttons.push(h("button", { class: "sp-btn primary", type: "button", text: label, on: { click: () => { confirming = item.id; render(ctx); } } }));
      }
      // Marketplace Schritt 3b: die Rückfrage stellt der Server (confirm_offer), nicht das Panel
      buttons.push(h("button", { class: "sp-btn danger", type: "button", text: "Löschen …", on: { click: () => ctx.send({ type: "extension_delete", id: item.id }) } }));
    }
    body.push(h("div", { class: "sp-row" }, buttons));
    return h("div", { class: "sp-card" }, body);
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
    refs.folder.textContent = `Ordner: ${last.folder} — je Erweiterung ein Unterordner mit manifest.json.`;
  }

  P.register("extensions", {
    title: "Erweiterungen",
    subtitle: "Aussehen, Verhalten, Skills",
    messages: ["extensions_info", "extension_result", "confirm_cancelled"],
    onConnected(ctx) {
      ctx.send({ type: "extensions_get" });
    },
    open(ctx) {
      refs = { list: h("div", { class: "sp-list" }), status: h("div", { class: "sp-status" }), folder: h("div", { class: "sp-muted sp-small" }) };
      ctx.body.appendChild(P.section("Installiert", [refs.status, refs.list]));
      ctx.body.appendChild(P.section("Hinweis", [
        h("div", { class: "sp-muted sp-small", text: "Erweiterungen ändern nur Farben, einen Stil-Hinweis für lokale Antworten oder antworten auf Stichwörter. Eigener Code, Netz- und Datenzugriffe sind nicht möglich. Geänderte Erweiterungen sind aus, bis du sie neu freigibst." }),
        refs.folder,
      ]));
      ctx.send({ type: "extensions_get" });
    },
    close() {
      refs = null;
      confirming = null;
    },
    onMessage(data, ctx) {
      if (data.type === "extensions_info") {
        last = { enabled: !!data.enabled, items: Array.isArray(data.items) ? data.items : [], folder: String(data.folder || "") };
        applyTheme(data.theme_vars || {});
        window.TrinityLayout?.apply(document, data.layout || {});    // D.6 Stufe 2: Layout an festen Stellen
        render(ctx);
      } else if (data.type === "extension_result" && refs) {
        P.status(refs.status, data.message || "", data.ok ? "ok" : "err");
      } else if (data.type === "confirm_cancelled" && data.action === "extension_delete" && refs) {
        P.status(refs.status, "Abgebrochen.", "");
      }
    },
  });
})();
