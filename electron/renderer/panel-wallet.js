"use strict";

// Panel „Wallet“ (Zieldatei 4.6, Plan-Schritt 5, 2026-11-10).
//
// - Anlegen: die 12 Wiederherstellungs-Wörter kommen GENAU EINMAL (wallet_created) und stehen nur so lange im Panel,
//   bis der Nutzer zwei vom Backend gewählte Stellen richtig abgetippt hat (wallet_check) oder das Panel schließt.
// - Ein/aus (nur ab 18, Selbstauskunft), Sperren, Netz, Grenzen, Freigabeliste — alles per wallet_update; das Backend
//   prüft dieselben Regeln (wallet_panel.py).
// - Offene Rückfragen mit Ja/Nein (payment_decide) und die letzten Buchungen.
// - Zahlungen löst dieses Panel NIE aus — die kommen nur von Aufgaben (payments.py).
// Alles per createElement/textContent (siehe panels.test.js), nie innerHTML.
(() => {
  const P = window.TrinityPanels;
  if (!P) return;
  const { h, clear } = P;

  const STATUS_LABEL = { pending: "wartet auf dich", approved: "freigegeben", sending: "wird gesendet", paid: "bezahlt",
    failed: "fehlgeschlagen", refused: "abgelehnt (Regel)", rejected: "von dir abgelehnt", expired: "abgelaufen",
    prepared: "vorbereitet — bitte selbst bezahlen" };
  const LIMIT_LABEL = { per_payment_eur: "je Zahlung", per_day_eur: "am Tag", per_month_eur: "im Monat" };
  let refs = null;
  let info = null;
  // Krypto in USDC, Karte in Euro (wie payments.amount_text)
  const amountText = (r) => (r.kind === "card" ? `${r.amount_eur} € per Karte` : `${r.amount_usdc} USDC (≈ ${r.amount_eur} €)`);
  let fresh = null;          // { words, positions } — nur bis zur bestandenen Prüfung

  function wordsBox(ctx) {
    const grid = h("ol", { class: "sp-list wallet-words" }, fresh.words.map((w) => h("li", { class: "sp-mono", text: w })));
    const inputs = fresh.positions.map((pos) => h("input", { class: "sp-input", type: "text",
      attrs: { "aria-label": `Wort Nummer ${pos}`, placeholder: `Wort ${pos}`, autocomplete: "off", spellcheck: "false" } }));
    const check = h("button", { class: "sp-btn primary", type: "button", text: "Prüfen", on: { click: () => {
      const answers = {};
      fresh.positions.forEach((pos, i) => { answers[pos] = inputs[i].value.trim().toLowerCase(); });
      ctx.send({ type: "wallet_check", answers });
    } } });
    return h("div", { class: "sp-card" }, [
      h("div", { class: "sp-card-title", text: "Deine 12 Wiederherstellungs-Wörter" }),
      h("div", { class: "sp-status err", text: "Schreib sie jetzt auf Papier. Trinity zeigt sie nur dieses eine Mal. Wer sie hat, hat das Geld — nie abfotografieren, nie weitergeben." }),
      grid,
      h("div", { class: "sp-muted sp-small", text: `Zur Kontrolle: tippe Wort ${fresh.positions.join(" und Wort ")} von deinem Zettel ab.` }),
      h("div", { class: "sp-row" }, [...inputs, check]),
    ]);
  }

  function render(ctx) {
    if (!refs) return;
    clear(refs.body);
    if (!info) {
      refs.body.appendChild(h("div", { class: "sp-empty", text: "Lade Wallet …" }));
      return;
    }
    const send = (payload) => { P.status(refs.status, "Speichere …"); ctx.send({ type: "wallet_update", ...payload }); };
    if (fresh) refs.body.appendChild(wordsBox(ctx));

    if (!info.exists) {
      refs.body.appendChild(P.section("Wallet anlegen", [
        h("div", { class: "sp-muted sp-small", text: "Trinity bekommt ein eigenes Wallet (USDC auf Base), um Aufgaben zu erledigen, die Geld kosten. Vor jeder Zahlung fragt Trinity dich; ohne Rückfrage nur aus einem Budget, das du einem Ziel gibst. Aufladen machst du selbst." }),
        h("button", { class: "sp-btn primary", type: "button", text: "Wallet anlegen", on: { click: () => {
          if (window.confirm("Wallet anlegen? Du bekommst gleich 12 Wörter, die du auf Papier notieren musst.")) ctx.send({ type: "wallet_create" });
        } } }),
      ]));
      return;
    }

    const toggle = h("button", { class: `sp-btn ${info.enabled ? "" : "primary"}`, type: "button",
      text: info.enabled ? "Ausschalten" : "Einschalten", attrs: info.enabled || info.age_confirmed ? {} : { disabled: "disabled" },
      title: info.age_confirmed ? "" : "Nur ab 18 (Selbstauskunft in der Einrichtung)",
      on: { click: () => send({ enabled: !info.enabled }) } });
    const lock = h("button", { class: `sp-btn ${info.locked ? "primary" : "danger"}`, type: "button",
      text: info.locked ? "Entsperren" : "Wallet sperren", on: { click: () => send({ locked: !info.locked }) } });
    const network = h("select", { class: "sp-select", attrs: { "aria-label": "Netz" } },
      (info.networks || []).map((n) => h("option", { value: n, text: n === "base" ? "Base" : "Base Sepolia (Test)" })));
    network.value = info.network;
    network.addEventListener("change", () => {
      if (window.confirm("Netz wechseln? Guthaben im anderen Netz bleibt dort, es wird nichts übertragen.")) send({ network: network.value });
      else network.value = info.network;
    });
    const copy = h("button", { class: "sp-btn", type: "button", text: "Adresse kopieren",
      on: { click: () => navigator.clipboard?.writeText(info.address).then(() => P.status(refs.status, "Adresse kopiert.", "ok")) } });
    const bal = info.balance;
    refs.body.appendChild(P.section("Wallet", [
      h("div", { class: "sp-row between" }, [
        h("span", { text: info.enabled ? (info.locked ? "Gesperrt — es wird nichts bezahlt." : "An") : "Aus" }),
        h("div", { class: "sp-row" }, [toggle, lock]),
      ]),
      h("div", { class: "sp-mono sp-small", text: info.address }),
      h("div", { class: "sp-row" }, [network, copy]),
      h("div", { text: bal ? `${bal.usdc} USDC (≈ ${bal.eur} €) · ${bal.eth} ETH für Gebühren` : "Kontostand gerade nicht abrufbar." }),
      h("div", { class: "sp-muted sp-small", text: `Ausgegeben heute ${info.spent.today} €, diesen Monat ${info.spent.month} €. Aufladen: USDC an die Adresse oben schicken (${info.network_label}); für Überweisungen braucht es etwas ETH für Gebühren.` }),
      h("button", { class: "sp-btn", type: "button", text: "Aktualisieren", on: { click: () => ctx.send({ type: "wallet_get" }) } }),
    ]));

    const limitInputs = Object.keys(LIMIT_LABEL).map((key) => {
      const input = h("input", { class: "sp-input", type: "number", attrs: { min: "0", max: "10000", step: "0.5", "aria-label": `Grenze ${LIMIT_LABEL[key]} in Euro` } });
      input.value = info.limits[key];
      return [key, input];
    });
    refs.body.appendChild(P.section("Grenzen (gelten immer, auch nach deiner Freigabe)", [
      ...limitInputs.map(([key, input]) => h("div", { class: "sp-row between" }, [h("span", { text: `${LIMIT_LABEL[key]} (€)` }), input])),
      h("button", { class: "sp-btn", type: "button", text: "Grenzen speichern", on: { click: () =>
        send({ limits: Object.fromEntries(limitInputs.map(([key, input]) => [key, input.value || "0"])) }) } }),
    ]));

    const allow = h("textarea", { class: "sp-input", attrs: { rows: "3", "aria-label": "Freigegebene Empfänger, einer je Zeile", placeholder: "api.beispiel.de\n0x…" } });
    allow.value = (info.allowlist || []).join("\n");
    refs.body.appendChild(P.section("Freigegebene Empfänger", [
      h("div", { class: "sp-muted sp-small", text: "Nur an diese Dienste (Domain) oder Adressen (0x…) zahlt Trinity aus einem Ziel-Budget ohne Rückfrage. Alles andere fragt Trinity vorher." }),
      allow,
      h("button", { class: "sp-btn", type: "button", text: "Liste speichern", on: { click: () =>
        send({ allowlist: allow.value.split(/\r?\n/).map((s) => s.trim()).filter(Boolean) }) } }),
    ]));

    // Plan-Schritt 6: eigene virtuelle Karte aus der Bank-App (dort das Limit setzen) — nur letzte 4 Ziffern sichtbar
    const cardOn = (info.kinds || []).includes("card");
    const cardItems = [h("div", { class: "sp-muted sp-small", text: "Für Shops ohne Krypto: lege in deiner Bank-App eine eigene virtuelle Karte mit niedrigem Limit an. Trinity setzt sie nur auf freigegebenen Shops und nach deiner Freigabe ein; bestätigen musst du in der Bank-App." })];
    if (info.card) {
      cardItems.push(
        h("div", { class: "sp-row between" }, [
          h("span", { text: `Karte •••• ${info.card.last4}, gültig bis ${info.card.exp}` }),
          h("button", { class: "sp-btn danger", type: "button", text: "Karte entfernen", on: { click: () => {
            if (window.confirm("Karte entfernen? Kartenzahlung wird ausgeschaltet.")) ctx.send({ type: "wallet_card_remove" });
          } } }),
        ]),
        h("button", { class: `sp-btn ${cardOn ? "" : "primary"}`, type: "button", text: cardOn ? "Kartenzahlung ausschalten" : "Kartenzahlung erlauben",
          on: { click: () => send({ kinds: cardOn ? (info.kinds || []).filter((k) => k !== "card") : [...(info.kinds || []), "card"] }) } }),
      );
    } else {
      const field = (label, attrs) => h("input", { class: "sp-input", type: "text", attrs: { "aria-label": label, placeholder: label, autocomplete: "off", ...attrs } });
      const number = field("Kartennummer", { inputmode: "numeric", maxlength: "23" });
      const month = field("MM", { inputmode: "numeric", maxlength: "2" });
      const year = field("JJ", { inputmode: "numeric", maxlength: "4" });
      const cvc = field("CVC", { inputmode: "numeric", maxlength: "4" });
      const name = field("Name auf der Karte", { maxlength: "60" });
      cardItems.push(h("div", { class: "sp-row" }, [number]), h("div", { class: "sp-row" }, [month, year, cvc]), h("div", { class: "sp-row" }, [name]),
        h("button", { class: "sp-btn", type: "button", text: "Karte hinterlegen", on: { click: () => {
          ctx.send({ type: "wallet_card_set", number: number.value, exp_month: month.value, exp_year: year.value, cvc: cvc.value, name: name.value });
          [number, month, year, cvc].forEach((el) => { el.value = ""; });          // nicht im Fenster stehen lassen
        } } }));
    }
    refs.body.appendChild(P.section("Karte", cardItems));

    if ((info.pending || []).length) {
      refs.body.appendChild(P.section("Wartet auf dich", info.pending.map((p) => h("div", { class: "sp-card" }, [
        h("div", { text: `${amountText(p)} an ${p.recipient}` }),
        h("div", { class: "sp-muted sp-small", text: p.purpose }),
        h("div", { class: "sp-row" }, [
          h("button", { class: "sp-btn primary", type: "button", text: "Zahlen", on: { click: () => ctx.send({ type: "payment_decide", id: p.id, approve: true }) } }),
          h("button", { class: "sp-btn", type: "button", text: "Nicht zahlen", on: { click: () => ctx.send({ type: "payment_decide", id: p.id, approve: false }) } }),
        ]),
      ]))));
    }
    const rows = (info.ledger || []).map((r) => h("li", { class: "sp-small", text:
      `${String(r.at || "").slice(0, 16).replace("T", " ")} · ${amountText(r)} · ${r.recipient} · ${r.purpose} · ${STATUS_LABEL[r.status] || r.status}${r.reason && r.status !== "paid" ? ` (${r.reason})` : ""}` }));
    refs.body.appendChild(P.section("Buchungen", [rows.length ? h("ul", { class: "sp-list" }, rows) : h("div", { class: "sp-empty", text: "Noch keine." })]));
  }

  P.register("wallet", {
    title: "Wallet",
    subtitle: "Eigenes Geld für Aufgaben — Rückfrage, Budget je Ziel, Grenzen",
    messages: ["wallet_info", "wallet_created", "wallet_check_result", "wallet_result"],
    open(ctx) {
      refs = { body: h("div"), status: h("div", { class: "sp-status", attrs: { "aria-live": "polite" } }) };
      ctx.body.append(refs.status, refs.body);
      render(ctx);
      ctx.send({ type: "wallet_get" });
    },
    close() {
      refs = null;
      fresh = null;          // die Wörter verschwinden mit dem Panel — Trinity zeigt sie nie wieder
    },
    onMessage(data, ctx) {
      if (!ctx.isOpen("wallet") || !refs) return;
      if (data.type === "wallet_info") {
        if (data.balance_skipped && info) data.balance = info.balance;      // Kontostand nur auf Anfrage neu (Netz)
        info = data;
        render(ctx);
      } else if (data.type === "wallet_created") {
        fresh = { words: Array.isArray(data.words) ? data.words.map(String) : [], positions: data.positions || [] };
        ctx.send({ type: "wallet_get" });
      } else if (data.type === "wallet_check_result") {
        P.status(refs.status, data.message || "", data.result === true ? "ok" : "err");
        if (data.result !== false) { fresh = null; render(ctx); }
      } else if (data.type === "wallet_result") {
        P.status(refs.status, data.message || "", data.ok ? "ok" : "err");
      }
    },
  });
})();
