"use strict";

// Sprachen und Stimmen (2026-11-12, Nutzer-Auftrag „Stimmen und Spracherkennung für möglichst alle Sprachen“).
// Geöffnet über Settings → „Sprachen und Stimmen …“. Je Sprache: erkennen und darin antworten (stt.languages,
// WS `languages_set`) und die lokale Piper-Stimme auf Knopfdruck laden (WS `piper_voice_get`, Prüfsumme im Backend).
// Nur Stimmen mit kommerziell nutzbarer Lizenz; Sprachen ohne solche Stimme fehlen hier ganz.
(() => {
  const P = window.TrinityPanels;
  if (!P) return;
  const { h, clear } = P;

  let refs = null;
  let rows = [];
  const pulling = new Map();       // Stimmen-ID -> Fortschritt in Prozent

  function voiceAction(ctx, voice) {
    if (!voice) return h("span", { class: "sp-muted sp-small", text: "keine freie Stimme" });
    if (voice.installed) return P.badge("Stimme da", "on");
    const busy = pulling.has(voice.id);
    return h("button", {
      class: "sp-btn", type: "button",
      text: busy ? `Lädt … ${pulling.get(voice.id)} %` : `Stimme laden (${voice.size_mb} MB)`,
      attrs: busy ? { disabled: "" } : {},
      on: { click: (event) => {
        pulling.set(voice.id, 0);
        event.currentTarget.disabled = true;
        event.currentTarget.textContent = "Lädt …";
        ctx.send({ type: "piper_voice_get", voice: voice.id });
      } },
    });
  }

  function render(ctx) {
    if (!refs) return;
    clear(refs.list);
    for (const row of rows) {
      const toggle = P.switchInput(row.enabled, (on) => { row.enabled = on; },
        `${row.name}: erkennen und in dieser Sprache antworten`);
      const name = `${row.name} · ${row.native}${row.primary ? " (bevorzugt)" : ""}`;
      refs.list.append(
        h("div", { class: "sp-row between" }, [h("div", { class: "sp-row" }, [toggle.el, h("span", { text: name })]),
          voiceAction(ctx, row.voice)]),
        row.voice ? h("div", { class: "sp-muted sp-small", text: `${row.voice.label} · Lizenz ${row.voice.license}` }) : null,
      );
    }
  }

  P.register("languages", {
    title: "Sprachen",
    subtitle: "Erkennen, antworten und sprechen — alles auf diesem PC",
    messages: ["languages_info", "languages_saved", "piper_voice_progress", "piper_voice_done"],
    open(ctx) {
      const list = h("div", { class: "sp-list" }, [h("div", { class: "sp-empty", text: "Lade Sprachen …" })]);
      const status = h("div", { class: "sp-status" });
      const save = h("button", {
        class: "sp-btn primary", type: "button", text: "Übernehmen",
        on: { click: () => {
          P.status(status, "Speichere …");
          ctx.send({ type: "languages_set", languages: rows.filter((r) => r.enabled).map((r) => r.code) });
        } },
      });
      refs = { list, status };
      ctx.body.append(
        P.section("Sprachen", [
          h("div", { class: "sp-muted sp-small", text: "In den gewählten Sprachen erkennt Trinity dich (gesprochen und getippt) und antwortet darin. Weniger Sprachen heißt weniger Verwechslungen bei kurzen Sätzen. Die erste bleibt bevorzugt." }),
          list, h("div", { class: "sp-row" }, [save]), status,
        ]),
        P.section("Stimmen", [
          h("div", { class: "sp-muted sp-small", text: "Ohne geladene Stimme antwortet Trinity in dieser Sprache nur als Text. Deutsch spricht die Stimme aus dem Setup, Englisch kokoro (sonst die englische Stimme hier)." }),
        ]),
      );
      ctx.send({ type: "languages_get" });
    },
    close() {
      refs = null;
    },
    onMessage(data, ctx) {
      if (data.type === "languages_info") {
        rows = Array.isArray(data.languages) ? data.languages : [];
        render(ctx);
        return;
      }
      if (data.type === "languages_saved") {
        if (refs) P.status(refs.status, data.message || "", data.ok ? "ok" : "err");
        return;
      }
      const row = rows.find((r) => r.voice && r.voice.id === data.voice);
      if (!row) return;                                   // eine Stimme aus dem Setup, nicht von hier
      if (data.type === "piper_voice_progress") {
        pulling.set(data.voice, Math.round((Number(data.fraction) || 0) * 100));
      } else {
        pulling.delete(data.voice);
        if (refs) P.status(refs.status, data.message || "", data.ok ? "ok" : "err");
        if (data.ok) ctx.send({ type: "languages_get" });
      }
      render(ctx);
    },
  });
})();
