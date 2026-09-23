"use strict";

// Models-Panel (Nutzer-Auftrag 2026-09-23, Aufgabe 2): Cloud-Provider-Keys,
// Routing-Modus, Status der lokalen Modelle.
//
// - Status kommt per WS `providers_get` -> `providers_info` (das Backend
//   liefert NIE einen Key, nur "gesetzt ja/nein" + die letzten 4 Zeichen).
// - Speichern läuft per IPC (window.trinityAPI.saveProviderSettings ->
//   electron/provider-settings.js prüft jeden Wert -> settings-io.js schreibt
//   config/settings.json atomar). Danach WS `providers_reload`: das Backend
//   liest die Datei neu, die Keys gelten sofort, ohne Neustart.
// - Test: WS `provider_test` -> kurzer Echt-Aufruf mit dem GESPEICHERTEN Key.
(() => {
  const P = window.TrinityPanels;
  if (!P) return;
  const { h, clear } = P;

  const MODE_LABELS = {
    local_first: ["Lokal zuerst", "Ollama beantwortet alles; Cloud-Provider springen nur ein, wenn die lokalen Modelle ausfallen."],
    cloud_first: ["Cloud zuerst", "Aktivierte Cloud-Provider antworten zuerst; Ollama ist der Fallback."],
    hybrid: ["Hybrid", "task_types mit eigenem Provider in llm_routing gehen in die Cloud, alles andere lokal."],
  };

  let refs = null;
  let lastInfo = null;
  // Status-Zeilen überleben das Neuzeichnen nach providers_reload: Meldung je
  // Provider (bzw. "_mode") merken und in die jeweils aktuelle Zeile schreiben.
  const notes = new Map();
  const lines = new Map();
  const testing = new Set();
  const testButtons = new Map();
  function note(key, text, kind) {
    notes.set(key, { text, kind });
    P.status(lines.get(key), text, kind);
  }
  function statusLine(key) {
    const line = h("div", { class: "sp-status" });
    lines.set(key, line);
    const saved = notes.get(key);
    if (saved) P.status(line, saved.text, saved.kind);
    return line;
  }

  function render(ctx) {
    if (!refs || !lastInfo) return;
    const info = lastInfo;

    // --- Routing-Modus ---
    clear(refs.mode);
    const select = h("select", { class: "sp-select", attrs: { "aria-label": "Routing-Modus" } },
      (info.routing_modes || Object.keys(MODE_LABELS)).map((m) => h("option", { value: m, text: (MODE_LABELS[m] || [m])[0] })));
    select.value = info.routing_mode || "local_first";
    const desc = h("div", { class: "sp-muted sp-small", text: (MODE_LABELS[select.value] || ["", ""])[1] });
    const modeStatus = statusLine("_mode");
    select.addEventListener("change", () => { desc.textContent = (MODE_LABELS[select.value] || ["", ""])[1]; });
    const saveMode = h("button", {
      class: "sp-btn primary", type: "button", text: "Übernehmen",
      on: { click: () => save(ctx, { routing_mode: select.value }, "_mode") },
    });
    refs.mode.append(h("div", { class: "sp-row" }, [select, saveMode]), desc, modeStatus);

    // --- Lokal ---
    clear(refs.local);
    const local = info.local || {};
    const reach = local.reachable;
    refs.local.append(
      h("div", { class: "sp-row between" }, [
        h("span", { text: "Ollama" }),
        P.h("span", { class: `sp-badge ${reach === true ? "on" : reach === false ? "err" : ""}`, text: reach === true ? "erreichbar" : reach === false ? "nicht erreichbar" : "wird geprüft" }),
      ]),
      h("div", { class: "sp-muted sp-small", text: `Primär ${local.primary || "?"} · Fallback ${local.fallback || "?"} · Code ${local.code || "?"}` }),
      h("div", { class: "sp-muted sp-small", text: `Installiert: ${(local.models || []).join(", ") || "—"}` }),
      h("div", { class: "sp-muted sp-small", text: `Claude (klassischer Pfad): ${info.claude_configured ? "Key aktiv" : "kein Key"}` })
    );

    // --- Provider ---
    clear(refs.providers);
    for (const p of info.providers || []) refs.providers.appendChild(providerCard(ctx, p));
  }

  function providerCard(ctx, p) {
    const resultLine = statusLine(p.name);
    const enabled = P.switchInput(p.enabled, () => {}, `${p.label} aktivieren`);
    const model = h("input", { class: "sp-input sp-grow", type: "text", value: p.default_model || "", attrs: { "aria-label": `${p.label} Standardmodell`, spellcheck: "false" } });
    const key = h("input", {
      class: "sp-input mono sp-grow", type: "password",
      attrs: {
        "aria-label": `${p.label} API-Key`, autocomplete: "off", spellcheck: "false",
        placeholder: p.key_set ? `gespeichert ${p.key_hint || ""} — neu eingeben zum Ersetzen` : "API-Key eingeben",
      },
    });
    const show = h("button", {
      class: "sp-btn", type: "button", text: "Anzeigen",
      on: { click: () => { key.type = key.type === "password" ? "text" : "password"; show.textContent = key.type === "password" ? "Anzeigen" : "Verbergen"; } },
    });
    const saveBtn = h("button", {
      class: "sp-btn primary", type: "button", text: "Speichern",
      on: {
        click: () => {
          const patch = { provider: p.name, enabled: enabled.input.checked, default_model: model.value.trim() };
          if (key.value.trim()) patch.api_key = key.value.trim();
          save(ctx, patch, p.name, () => { key.value = ""; });
        },
      },
    });
    const testBtn = h("button", {
      class: "sp-btn", type: "button", text: "Test",
      on: {
        click: () => {
          if (key.value.trim()) return note(p.name, "Erst speichern — der Test nutzt den gespeicherten Key.", "err");
          note(p.name, "Teste …");
          testBtn.disabled = true;
          testing.add(p.name);
          ctx.send({ type: "provider_test", provider: p.name });
        },
      },
    });
    testBtn.disabled = testing.has(p.name);
    testButtons.set(p.name, testBtn);
    const removeBtn = p.key_set && !p.key_from_legacy ? h("button", {
      class: "sp-btn danger", type: "button", text: "Key entfernen",
      on: {
        click: () => {
          if (!window.confirm(`API-Key für ${p.label} wirklich entfernen?`)) return;
          save(ctx, { provider: p.name, remove_key: true, enabled: false }, p.name);
        },
      },
    }) : null;
    const badges = h("div", { class: "sp-row" }, [
      P.badge(p.enabled ? "aktiv" : "inaktiv", p.enabled ? "on" : "off"),
      P.badge(p.key_set ? (p.key_from_legacy ? "Key (anthropic.api_key)" : `Key ${p.key_hint || "gesetzt"}`) : "kein Key", p.key_set ? "cyan" : "warn"),
      p.sdk_available ? null : P.badge("SDK fehlt", "err"),
    ]);
    return h("div", { class: "sp-card" }, [
      h("div", { class: "sp-row between" }, [h("div", { class: "sp-card-title", text: p.label }), h("div", { class: "sp-row" }, [h("span", { class: "sp-muted sp-small", text: "aktiv" }), enabled.el])]),
      badges,
      h("div", { class: "sp-row" }, [h("span", { class: "sp-muted sp-small", text: "Modell" }), model]),
      h("div", { class: "sp-row" }, [key, show]),
      h("div", { class: "sp-row" }, [saveBtn, testBtn, removeBtn]),
      resultLine,
    ]);
  }

  async function save(ctx, patch, key, onSuccess) {
    if (typeof ctx.api?.saveProviderSettings !== "function") {
      note(key, "Speichern ist in diesem Fenster nicht verfügbar (IPC fehlt).", "err");
      return;
    }
    note(key, "Speichere …");
    let result = null;
    try {
      result = await ctx.api.saveProviderSettings(patch);
    } catch (err) {
      result = { ok: false, error: String(err && err.message ? err.message : err) };
    }
    if (!result || !result.ok) {
      note(key, (result && result.error) || "Speichern fehlgeschlagen.", "err");
      return;
    }
    if (onSuccess) onSuccess();
    note(key, "Gespeichert — gilt sofort, ohne Neustart.", "ok");
    ctx.send({ type: "providers_reload" });
  }

  P.register("models", {
    title: "Models",
    subtitle: "Lokale Modelle, Cloud-Provider und Routing",
    messages: ["providers_info", "provider_test_result"],
    open(ctx) {
      const mode = h("div", { class: "sp-list" });
      const local = h("div", { class: "sp-list" });
      const providers = h("div", { class: "sp-list" }, [h("div", { class: "sp-empty", text: "Lade Provider …" })]);
      refs = { mode, local, providers };
      ctx.body.append(
        P.section("Routing-Modus", [mode]),
        P.section("Lokal (Ollama)", [local]),
        P.section("Cloud-Provider", [
          h("div", { class: "sp-muted sp-small", text: "Keys werden nur in config/settings.json gespeichert (nicht in Git) und nie angezeigt." }),
          providers,
        ])
      );
      ctx.send({ type: "providers_get" });
    },
    close() {
      refs = null;
      lines.clear();
    },
    onMessage(data, ctx) {
      if (data.type === "providers_info") {
        lastInfo = data;
        if (ctx.isOpen("models")) render(ctx);
        return;
      }
      // Kein Neuzeichnen (würde gerade getippte Keys anderer Provider löschen) —
      // nur Statuszeile + Test-Knopf dieses Providers aktualisieren.
      testing.delete(data.provider);
      note(data.provider, data.message || (data.ok ? "OK" : "Fehlgeschlagen"), data.ok ? "ok" : "err");
      const button = testButtons.get(data.provider);
      if (button) button.disabled = false;
    },
  });
})();
