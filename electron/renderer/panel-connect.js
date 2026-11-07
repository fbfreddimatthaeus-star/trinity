"use strict";

// Connections-Panel (Nutzer-Auftrag 2026-09-23, Aufgabe 3): Trinity Connect —
// verbundene Geräte (online/offline), Verbindungs-URL + Master-Token zum
// Kopieren, Live-Feed der Nachrichten, Gerät entfernen, Test-Push. Dazu der
// Status der übrigen Verbindungen (Telegram, Dashboard).
//
// Alles läuft über den bestehenden HUD-WebSocket (8765) — der Renderer spricht
// Port 8766 nie selbst an, die CSP (connect-src ws://localhost:8765) bleibt
// unverändert. Kopieren über IPC (Electron-clipboard), weil
// navigator.clipboard in file://-Fenstern nicht zuverlässig verfügbar ist.
(() => {
  const P = window.TrinityPanels;
  if (!P) return;
  const { h, clear } = P;

  let refs = null;
  let state = null;
  const feed = [];

  async function copy(ctx, text, line, what) {
    let ok = false;
    try {
      if (typeof ctx.api?.copyToClipboard === "function") ok = await ctx.api.copyToClipboard(text);
      else if (navigator.clipboard) {
        await navigator.clipboard.writeText(text);
        ok = true;
      }
    } catch (err) {
      ok = false;
    }
    P.status(line, ok ? `${what} kopiert.` : "Kopieren fehlgeschlagen.", ok ? "ok" : "err");
  }

  function renderFeed() {
    if (!refs) return;
    clear(refs.feed);
    if (!feed.length) {
      refs.feed.appendChild(h("li", { class: "sp-empty", text: "Noch keine Nachrichten von Geräten." }));
      return;
    }
    for (const m of feed.slice(-30).reverse()) {
      const time = m.timestamp ? new Date(m.timestamp).toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit", second: "2-digit" }) : "";
      refs.feed.appendChild(h("li", {}, [
        h("span", { class: "dir", text: m.direction === "in" ? "→ T" : "T →" }),
        h("span", { class: "sp-grow" }, [h("strong", { text: `${m.device_name || "?"} ` }), m.text || ""]),
        h("span", { class: "sp-muted sp-small", text: time }),
      ]));
    }
  }

  function render(ctx) {
    if (!refs || !state) return;
    const s = state;
    clear(refs.server);
    const tokenField = h("input", { class: "sp-input mono sp-grow", type: "password", value: s.master_token || "", attrs: { readonly: "readonly", "aria-label": "Master-Token" } });
    const copyLine = h("div", { class: "sp-status" });
    const showBtn = h("button", {
      class: "sp-btn", type: "button", text: "Anzeigen",
      on: { click: () => { tokenField.type = tokenField.type === "password" ? "text" : "password"; showBtn.textContent = tokenField.type === "password" ? "Anzeigen" : "Verbergen"; } },
    });
    refs.server.append(
      h("div", { class: "sp-row between" }, [
        h("span", { text: `Port ${s.port} · ${s.lan ? "im WLAN erreichbar" : "nur dieser PC"}` }),
        P.badge(!s.enabled ? "aus" : s.running ? "läuft" : "gestoppt", !s.enabled ? "off" : s.running ? "on" : "err"),
      ]),
      h("div", { class: "sp-muted sp-small", text: "Verbindungs-URL" }),
      h("div", { class: "sp-row" }, [
        h("span", { class: "sp-mono sp-grow", text: s.url }),
        h("button", { class: "sp-btn", type: "button", text: "Kopieren", on: { click: () => copy(ctx, s.url, copyLine, "URL") } }),
      ]),
      h("div", { class: "sp-muted sp-small", text: "Master-Token (für Registrierung neuer Geräte — geheim halten)" }),
      h("div", { class: "sp-row" }, [
        tokenField, showBtn,
        h("button", { class: "sp-btn", type: "button", text: "Kopieren", on: { click: () => copy(ctx, s.master_token || "", copyLine, "Master-Token") } }),
      ]),
      copyLine,
      h("div", { class: "sp-muted sp-small", text: `Rate-Limit: ${s.rate_limit_per_minute} Anfragen/Minute pro Token · Beispiel: python connect_example.py` })
    );

    clear(refs.devices);
    const devices = s.devices || [];
    if (!devices.length) refs.devices.appendChild(h("div", { class: "sp-empty", text: "Noch kein Gerät registriert." }));
    for (const d of devices) {
      const line = h("div", { class: "sp-status" });
      refs.devices.appendChild(h("div", { class: "sp-card" }, [
        h("div", { class: "sp-row between" }, [
          h("div", { class: "sp-row" }, [h("span", { class: `sp-dot ${d.online ? "on" : ""}` }), h("span", { class: "sp-card-title", text: d.name })]),
          P.badge(d.online ? "online" : "offline", d.online ? "on" : "off"),
        ]),
        h("div", { class: "sp-muted sp-small", text: `${d.type} · ${d.capabilities && d.capabilities.length ? d.capabilities.join(", ") : "keine Fähigkeiten angegeben"}` }),
        h("div", { class: "sp-muted sp-small", text: `Registriert ${ctx.formatDate(d.created_at)} · zuletzt aktiv ${d.last_seen ? ctx.formatDate(d.last_seen) : "nie"}` }),
        h("div", { class: "sp-row" }, [
          h("button", {
            class: "sp-btn danger", type: "button", text: "Entfernen",
            on: {
              click: () => {
                if (!window.confirm(`Gerät „${d.name}“ entfernen? Sein Token wird ungültig.`)) return;
                P.status(line, "Entferne …");
                ctx.send({ type: "connect_remove_device", device_id: d.device_id });
              },
            },
          }),
        ]),
        line,
      ]));
    }

    clear(refs.other);
    const tg = s.telegram || {};
    const dash = s.dashboard || {};
    refs.other.append(
      h("div", { class: "sp-row between" }, [h("span", { text: "Telegram-Bot" }), P.badge(tg.configured ? (tg.chat_id_known ? "verbunden" : "Chat-ID fehlt") : "nicht eingerichtet", tg.configured ? (tg.chat_id_known ? "on" : "warn") : "off")]),
      h("div", { class: "sp-row between" }, [h("span", { text: `Dashboard (Port ${dash.port || "?"})` }), P.badge(dash.running ? "läuft" : "aus", dash.running ? "on" : "off")]),
      telegramSetup(ctx, tg)
    );
  }

  // 2026-11-07 (Zieldatei 7.1 Kriterium 8): Telegram ohne settings.json einrichten. Der Token geht per IPC
  // (window.trinityAPI.saveTelegramSettings) in den geschützten Speicher — nie über WebSocket, nie angezeigt.
  function telegramSetup(ctx, tg) {
    const token = h("input", { class: "sp-input mono sp-grow", type: "password",
      attrs: { "aria-label": "Telegram-Bot-Token", placeholder: tg.configured ? "Token gespeichert — leer lassen, um ihn zu behalten" : "Bot-Token von @BotFather", autocomplete: "off" } });
    const userId = h("input", { class: "sp-input mono sp-grow", type: "text",
      attrs: { "aria-label": "Telegram-Nutzer-ID", placeholder: "deine Nutzer-ID (nur Ziffern, z.B. über @userinfobot)" } });
    const line = h("div", { class: "sp-status" });
    const save = h("button", { class: "sp-btn primary", type: "button", text: "Telegram speichern", on: { click: async () => {
      const patch = {};
      if (token.value.trim()) patch.bot_token = token.value.trim();
      if (userId.value.trim()) patch.allowed_user_id = userId.value.trim();
      if (typeof ctx.api?.saveTelegramSettings !== "function") return P.status(line, "Speichern geht nur im Trinity-Fenster.", "err");
      const result = await ctx.api.saveTelegramSettings(patch);
      token.value = "";
      P.status(line, result && result.ok ? "Gespeichert — wirkt nach einem Neustart von Trinity. Dann dem Bot einmal schreiben." : (result && result.error) || "Fehler.", result && result.ok ? "ok" : "err");
    } } });
    return h("div", { class: "sp-list" }, [
      h("div", { class: "sp-muted sp-small", text: "Telegram einrichten (für Genehmigungen und Rückfragen): Bot bei @BotFather anlegen, Token und deine Nutzer-ID hier eintragen." }),
      token, userId, h("div", { class: "sp-row" }, [save]), line,
    ]);
  }

  P.register("connect", {
    title: "Connections",
    subtitle: "Trinity Connect: Geräte und Apps, die mit Trinity sprechen",
    messages: ["connect_status", "connect_event", "connect_message", "connect_device_removed", "connect_push_result"],
    open(ctx) {
      const server = h("div", { class: "sp-list" }, [h("div", { class: "sp-empty", text: "Lade Status …" })]);
      const devices = h("div", { class: "sp-list" });
      const feedList = h("ul", { class: "sp-list sp-feed" });
      const other = h("div", { class: "sp-list" });
      const pushLine = h("div", { class: "sp-status" });
      refs = { server, devices, feed: feedList, other, pushLine };
      const pushBtn = h("button", {
        class: "sp-btn", type: "button", text: "Test-Push an alle Geräte",
        on: { click: () => { P.status(pushLine, "Sende …"); ctx.send({ type: "connect_test_push" }); } },
      });
      ctx.body.append(
        P.section("Trinity Connect", [server]),
        P.section("Geräte", [devices, h("div", { class: "sp-row" }, [pushBtn]), pushLine]),
        P.section("Live-Feed", [feedList]),
        P.section("Weitere Verbindungen", [other])
      );
      renderFeed();
      ctx.send({ type: "connect_status" });
    },
    close() {
      refs = null;
    },
    onMessage(data, ctx) {
      if (data.type === "connect_status") {
        state = data;
        feed.length = 0;
        feed.push(...(data.feed || []));
        if (ctx.isOpen("connect")) {
          render(ctx);
          renderFeed();
        }
      } else if (data.type === "connect_message") {
        feed.push(data);
        if (feed.length > 60) feed.splice(0, feed.length - 60);
        if (ctx.isOpen("connect")) renderFeed();
      } else if (data.type === "connect_event") {
        if (ctx.isOpen("connect")) ctx.send({ type: "connect_status" });
      } else if (data.type === "connect_push_result" && refs) {
        const n = (data.delivered || []).length;
        const q = (data.queued || []).length;
        P.status(refs.pushLine, n || q ? `Zugestellt: ${n} · in Warteschlange (offline): ${q}` : "Keine Geräte registriert.", n || q ? "ok" : "");
      }
    },
  });
})();
