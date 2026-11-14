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

  // 2026-11-14 (Zieldatei Anhang E.2): Kontakte. Person, Trinity-Identität und Endpunkt sind getrennt:
  // Geräte sind nur Verweise auf Trinity Connect und geben keine Rechte ("Zugriff: keiner", Regel ⑦).
  // Notizen liegen im Vault unter Kontakte/, Bilder kommen als Daten-URL (CSP img-src data:).
  const MAX_IMAGE = 300000;
  const CUSTOM_CATEGORY = "__eigene__";
  let contacts = null;
  let editing = null; // null = Formular zu, {} = neuer Kontakt, sonst der Kontakt in Bearbeitung
  let pendingImage; // undefined = Bild behalten, "" = entfernen, Daten-URL = neues Bild

  function deviceName(id) {
    const d = (state?.devices || []).find((x) => x.device_id === id);
    return d ? d.name : "Gerät entfernt";
  }

  function openForm(ctx, c) {
    editing = c;
    pendingImage = undefined;
    renderForm(ctx);
    refs?.formName?.focus?.();
  }

  function contactCard(ctx, c) {
    const line = h("div", { class: "sp-status" });
    const devices = (c.endpoints || []).map(deviceName);
    return h("div", { class: "sp-card" }, [
      h("div", { class: "sp-row" }, [
        c.image ? h("img", { class: "sp-avatar", attrs: { src: c.image, alt: "" } }) : null,
        h("span", { class: "sp-card-title sp-grow", text: c.name }),
        c.category ? P.badge(c.category, "cyan") : null,
      ]),
      c.context ? h("div", { class: "sp-small", text: c.context }) : null,
      h("div", { class: "sp-muted sp-small", text: `Geräte: ${devices.length ? devices.join(", ") : "keine"} · Trinity-Identität: keine (geplant) · Zugriff: ${c.access || "keiner"}` }),
      h("div", { class: "sp-row" }, [
        h("button", { class: "sp-btn", type: "button", text: "Bearbeiten", attrs: { "aria-label": `${c.name} bearbeiten` }, on: { click: () => openForm(ctx, c) } }),
        h("button", {
          class: "sp-btn danger", type: "button", text: "Löschen", attrs: { "aria-label": `${c.name} löschen` },
          on: {
            click: () => {
              if (!window.confirm(`Kontakt „${c.name}“ löschen? Notiz und Bild im Vault werden entfernt.`)) return;
              P.status(line, "Lösche …");
              ctx.send({ type: "contact_delete", slug: c.slug });
            },
          },
        }),
      ]),
      line,
    ]);
  }

  function renderContacts(ctx) {
    if (!refs || !contacts) return;
    clear(refs.contacts);
    if (!contacts.enabled) {
      refs.contacts.appendChild(h("div", { class: "sp-empty", text: "Kontakte sind ausgeschaltet (contacts.enabled in den Einstellungen)." }));
    } else if (!contacts.vault_ok) {
      refs.contacts.appendChild(h("div", { class: "sp-empty", text: "Kein Vault verbunden. Kontakte liegen als Notizen im Vault-Ordner Kontakte/." }));
    } else if (!(contacts.contacts || []).length) {
      refs.contacts.appendChild(h("div", { class: "sp-empty", text: "Noch keine Kontakte." }));
    } else {
      for (const c of contacts.contacts) refs.contacts.appendChild(contactCard(ctx, c));
    }
  }

  function renderForm(ctx) {
    if (!refs) return;
    clear(refs.contactForm);
    refs.formName = null;
    if (!contacts || !contacts.enabled || !contacts.vault_ok) return;
    if (!editing) {
      refs.contactForm.appendChild(h("div", { class: "sp-row" }, [
        h("button", { class: "sp-btn primary", type: "button", text: "Kontakt hinzufügen", on: { click: () => openForm(ctx, {}) } }),
      ]));
      return;
    }
    const c = editing;
    const presets = contacts.categories || [];
    const custom = !!c.category && !presets.includes(c.category);
    const name = h("input", { class: "sp-input", type: "text", value: c.name || "", attrs: { "aria-label": "Name", maxlength: "80", placeholder: "Name" } });
    const customField = h("input", { class: "sp-input sp-grow", type: "text", value: custom ? c.category : "", attrs: { "aria-label": "Eigene Kategorie", maxlength: "40", placeholder: "eigene Kategorie" } });
    const category = h("select", { class: "sp-select", attrs: { "aria-label": "Kategorie des Kontakts" }, on: { change: () => { customField.hidden = category.value !== CUSTOM_CATEGORY; } } }, [
      h("option", { value: "", text: "ohne Kategorie" }),
      ...presets.map((p) => h("option", { value: p, text: p })),
      h("option", { value: CUSTOM_CATEGORY, text: "eigene …" }),
    ]);
    category.value = custom ? CUSTOM_CATEGORY : c.category || "";
    customField.hidden = category.value !== CUSTOM_CATEGORY;
    const context = h("textarea", { class: "sp-input", value: c.context || "", attrs: { rows: "3", maxlength: "2000", "aria-label": "Kontext", placeholder: "Wer ist das, worauf achten? Bleibt lokal im Vault." } });
    const line = h("div", { class: "sp-status" });
    const imageInput = h("input", {
      type: "file", attrs: { accept: "image/png,image/jpeg,image/webp", "aria-label": "Bild wählen" },
      on: {
        change: () => {
          const file = imageInput.files && imageInput.files[0];
          if (!file) return;
          if (file.size > MAX_IMAGE) {
            imageInput.value = "";
            P.status(line, "Bild zu groß (höchstens 300 KB).", "err");
            return;
          }
          const reader = new FileReader();
          reader.onload = () => { pendingImage = String(reader.result || ""); P.status(line, "Bild übernommen. Es wird beim Speichern abgelegt.", "ok"); };
          reader.onerror = () => P.status(line, "Bild konnte nicht gelesen werden.", "err");
          reader.readAsDataURL(file);
        },
      },
    });
    const removeImage = c.image ? h("button", { class: "sp-btn", type: "button", text: "Bild entfernen", on: { click: () => { pendingImage = ""; P.status(line, "Bild wird beim Speichern entfernt."); } } }) : null;
    const devices = state?.devices || [];
    const checks = devices.map((d) => {
      const box = h("input", { type: "checkbox", attrs: { "aria-label": `Gerät ${d.name}` } });
      box.checked = (c.endpoints || []).includes(d.device_id);
      return { id: d.device_id, box, el: h("label", { class: "sp-check" }, [box, h("span", { text: d.name })]) };
    });
    const save = () => {
      if (!name.value.trim()) {
        P.status(line, "Name fehlt.", "err");
        return;
      }
      const msg = {
        type: "contact_save", name: name.value.trim(),
        category: category.value === CUSTOM_CATEGORY ? customField.value.trim() : category.value,
        context: context.value, endpoints: checks.filter((x) => x.box.checked).map((x) => x.id),
      };
      if (c.slug) msg.slug = c.slug;
      if (pendingImage !== undefined) msg.image = pendingImage;
      P.status(line, "Speichere …");
      ctx.send(msg);
    };
    refs.formName = name;
    refs.formLine = line;
    refs.contactForm.appendChild(h("div", { class: "sp-card" }, [
      h("div", { class: "sp-card-title", text: c.slug ? `Kontakt bearbeiten: ${c.name}` : "Neuer Kontakt" }),
      name,
      h("div", { class: "sp-row" }, [category, customField]),
      context,
      h("div", { class: "sp-row" }, [h("span", { class: "sp-small", text: "Bild (optional)" }), imageInput, removeImage]),
      h("div", { class: "sp-muted sp-small", text: devices.length ? "Eigene Geräte, die diese Person nutzt. Nur ein Verweis, er gibt keine Rechte:" : "Keine eigenen Geräte in Trinity Connect, also nichts zu verknüpfen." }),
      ...checks.map((x) => x.el),
      h("div", { class: "sp-muted sp-small", text: "Zugriff: keiner. Der Kontakt bekommt weder Gedächtnis noch Vault, Dateien oder Gespräche." }),
      h("div", { class: "sp-row" }, [
        h("button", { class: "sp-btn primary", type: "button", text: "Speichern", on: { click: save } }),
        h("button", { class: "sp-btn", type: "button", text: "Abbrechen", on: { click: () => { editing = null; renderForm(ctx); } } }),
      ]),
      line,
    ]));
  }

  P.register("connect", {
    title: "Connections",
    subtitle: "Kontakte, eigene Geräte (Trinity Connect) und Integrationen",
    messages: ["connect_status", "connect_event", "connect_message", "connect_device_removed", "connect_push_result",
      "contacts_list", "contact_saved", "contact_deleted"],
    open(ctx) {
      const server = h("div", { class: "sp-list" }, [h("div", { class: "sp-empty", text: "Lade Status …" })]);
      const devices = h("div", { class: "sp-list" });
      const feedList = h("ul", { class: "sp-list sp-feed" });
      const other = h("div", { class: "sp-list" });
      const pushLine = h("div", { class: "sp-status" });
      const contactList = h("div", { class: "sp-list" }, [h("div", { class: "sp-empty", text: "Lade Kontakte …" })]);
      const contactForm = h("div", { class: "sp-list" });
      const contactsLine = h("div", { class: "sp-status" });
      refs = { server, devices, feed: feedList, other, pushLine, contacts: contactList, contactForm, contactsLine };
      editing = null;
      const pushBtn = h("button", {
        class: "sp-btn", type: "button", text: "Test-Push an alle Geräte",
        on: { click: () => { P.status(pushLine, "Sende …"); ctx.send({ type: "connect_test_push" }); } },
      });
      ctx.body.append(
        P.section("Kontakte", [contactList, contactsLine, contactForm]),
        P.section("Trinity anderer Personen", [
          h("div", { class: "sp-muted sp-small", text: "Verbindungen zu Trinity-Instanzen anderer Personen brauchen gegenseitige Bestätigung, eine prüfbare Identität, verschlüsselte Übertragung und eine widerrufbare Freigabe. Bis das gebaut ist, spricht Trinity mit keiner fremden Instanz." }),
        ], P.badge("geplant", "off")),
        P.section("Trinity Connect", [server]),
        P.section("Geräte", [devices, h("div", { class: "sp-row" }, [pushBtn]), pushLine]),
        P.section("Live-Feed", [feedList]),
        P.section("Weitere Verbindungen", [other])
      );
      renderFeed();
      ctx.send({ type: "connect_status" });
      ctx.send({ type: "contacts_get" });
    },
    close() {
      refs = null;
      editing = null;
    },
    onMessage(data, ctx) {
      if (data.type === "connect_status") {
        state = data;
        feed.length = 0;
        feed.push(...(data.feed || []));
        if (ctx.isOpen("connect")) {
          render(ctx);
          renderFeed();
          renderContacts(ctx);
        }
      } else if (data.type === "connect_message") {
        feed.push(data);
        if (feed.length > 60) feed.splice(0, feed.length - 60);
        if (ctx.isOpen("connect")) renderFeed();
      } else if (data.type === "connect_event") {
        if (ctx.isOpen("connect")) ctx.send({ type: "connect_status" });
      } else if (data.type === "contacts_list") {
        contacts = data;
        renderContacts(ctx);
        if (!editing) renderForm(ctx);
      } else if (data.type === "contact_saved" && refs) {
        if (data.ok) {
          editing = null;
          renderForm(ctx);
          P.status(refs.contactsLine, data.message || "Gespeichert.", "ok");
        } else {
          P.status(refs.formLine || refs.contactsLine, data.message || "Speichern fehlgeschlagen.", "err");
        }
      } else if (data.type === "contact_deleted" && refs) {
        P.status(refs.contactsLine, data.ok ? "Kontakt gelöscht." : "Löschen fehlgeschlagen.", data.ok ? "ok" : "err");
      } else if (data.type === "connect_push_result" && refs) {
        const n = (data.delivered || []).length;
        const q = (data.queued || []).length;
        P.status(refs.pushLine, n || q ? `Zugestellt: ${n} · in Warteschlange (offline): ${q}` : "Keine Geräte registriert.", n || q ? "ok" : "");
      }
    },
  });
})();
