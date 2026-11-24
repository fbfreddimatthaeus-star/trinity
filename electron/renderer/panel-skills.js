"use strict";

// Skills-Panel (Nutzer-Auftrag 2026-09-23, Aufgabe 4 — Trinity Learn Mode).
//
// - Oben: "Neues Thema lernen" + Zeit-Slider (5 min – 8 h) + Tiefe + Starten
//   (WS `learn_start`).
// - Während einer Session: aktuelles Unterthema, Fortschrittsbalken, Restzeit
//   (läuft sekündlich im Renderer aus `deadline_epoch` herunter), Abbrechen
//   (WS `learn_cancel`). Fortschritt kommt per Broadcast `learn_progress`.
// - Liste der gelernten Skills (WS `skills_get` -> `skills_info`): Datum,
//   Tiefe, Tags; je Skill "Details anzeigen" (`skill_details`), "Kontext
//   aktivieren" (`skill_activate` — geht dann in jede Antwort ein) und
//   "Löschen" (`skill_delete`, landet im Vault-Papierkorb Skills/.trash).
// - `learn_complete` -> "Skill erworben"-Karte im Verlauf (auch wenn das
//   Panel zu ist) + pulsierender Punkt am Rail-Button, solange gelernt wird.
(() => {
  const P = window.TrinityPanels;
  if (!P) return;
  const { h, clear } = P;

  const DURATIONS = [5, 10, 15, 20, 30, 45, 60, 90, 120, 180, 240, 300, 360, 420, 480];
  const DEPTHS = [["shallow", "oberflächlich"], ["standard", "standard"], ["deep", "tief"]];
  const STATUS_LABEL = { pending: "wartet", running: "läuft", done: "fertig", incomplete: "unvollständig", failed: "fehlgeschlagen" };
  // Lernauftrag nach Zieldatei E.4: erlaubte Quellen, Betriebsmodell, Ergebnisart (Backend prüft dieselben Schlüssel).
  const SOURCES = [["wikipedia", "Wikipedia"], ["fach", "Fachquellen (Stack Overflow, arXiv)"], ["web", "freie Websuche"], ["perplexity", "Perplexity (Cloud, nur wenn eingerichtet)"]];
  const MODES = [["settings", "wie eingestellt (Datenschleuse entscheidet)"], ["local", "nur lokal (keine Cloud-Modelle)"]];
  const RESULTS = [["summary", "Zusammenfassung"], ["plan", "Lernplan"], ["glossary", "Glossar"], ["exercises", "Übungen"], ["report", "Bericht"]];
  const ASSESSMENT_TITLE = "Eigene Recherche, nicht bestätigt — geht nicht ins Faktengedächtnis";

  let refs = null;
  let skills = [];
  let session = null;
  let lastResult = null;
  let detailSlug = null;
  let ticker = null;
  const learningDot = () => document.getElementById("skills-learning-dot");

  function durationText(minutes) {
    if (minutes < 60) return `${minutes} min`;
    const hrs = Math.floor(minutes / 60);
    const rest = minutes % 60;
    return rest ? `${hrs} h ${rest} min` : `${hrs} h`;
  }

  function remainingText(seconds) {
    const s = Math.max(0, Math.round(seconds));
    const m = Math.floor(s / 60);
    const hrs = Math.floor(m / 60);
    if (hrs) return `${hrs}:${String(m % 60).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
    return `${m}:${String(s % 60).padStart(2, "0")}`;
  }

  function updateDot() {
    const dot = learningDot();
    if (dot) dot.hidden = !(session && session.active);
  }

  function renderSession(ctx) {
    if (!refs) return;
    clear(refs.session);
    if (!session || !session.active) {
      refs.sessionSection.hidden = true;
      return;
    }
    refs.sessionSection.hidden = false;
    const bar = h("div");
    bar.style.width = `${Math.round((session.progress || 0) * 100)}%`;
    const remaining = h("span", { class: "sp-mono" });
    refs.remaining = remaining;
    refs.session.append(
      h("div", { class: "sp-row between" }, [h("div", { class: "sp-card-title", text: session.topic }), P.badge(session.depth_label || session.depth, "cyan")]),
      h("div", { class: "sp-muted", text: session.current_subtopic ? `Gerade: ${session.current_subtopic}` : session.phase_label || "" }),
      session.result_label ? h("div", { class: "sp-muted sp-small", text: `Ergebnis: ${session.result_label} · Quellen: ${(session.sources_labels || []).join(", ") || "—"} · ${session.mode_label || ""}` }) : null,
      h("div", { class: "sp-progress", attrs: { role: "progressbar", "aria-valuemin": 0, "aria-valuemax": 100, "aria-valuenow": Math.round((session.progress || 0) * 100) } }, [bar]),
      h("div", { class: "sp-row between" }, [h("span", { class: "sp-muted sp-small", text: `${Math.round((session.progress || 0) * 100)} % · ${session.phase_label || ""}` }), h("span", { class: "sp-small" }, ["Rest ", remaining])]),
      h("div", {}, (session.subtopics || []).map((s) => h("span", { class: `sp-chip ${s.status}`, text: `${s.name} · ${STATUS_LABEL[s.status] || s.status}` }))),
      h("div", { class: "sp-row" }, [h("button", {
        class: "sp-btn danger", type: "button", text: "Abbrechen",
        on: { click: () => { if (window.confirm("Lern-Session abbrechen? Bisher Gelerntes wird gespeichert.")) ctx.send({ type: "learn_cancel" }); } },
      })])
    );
    tick();
  }

  function tick() {
    if (!refs || !refs.remaining || !session || !session.active) return;
    refs.remaining.textContent = remainingText(session.deadline_epoch - Date.now() / 1000);
  }

  function renderList(ctx) {
    if (!refs) return;
    clear(refs.list);
    if (detailSlug) return;
    if (!skills.length) {
      refs.list.appendChild(h("div", { class: "sp-empty", text: "Noch keine Skills. Starte oben ein Thema — oder sag: „Lerne alles über Rust, 30 Minuten“." }));
      return;
    }
    for (const skill of skills) {
      const line = h("div", { class: "sp-status" });
      const tags = (skill.tags || []).slice(0, 6).map((t) => h("span", { class: "sp-chip", text: `#${t}` }));
      refs.list.appendChild(h("div", { class: "sp-card" }, [
        h("div", { class: "sp-row between" }, [h("div", { class: "sp-card-title", text: skill.topic }), h("div", { class: "sp-row" }, [
          skill.status && skill.status !== "complete" ? P.badge(skill.status === "cancelled" ? "abgebrochen" : "teilweise", "warn") : null,
          h("span", { class: "sp-badge", text: skill.assessment || "Einschätzung", title: ASSESSMENT_TITLE }),
        ])]),
        h("div", { class: "sp-muted sp-small", text: `Gelernt ${ctx.formatDate(skill.learned_at)} · Tiefe ${skill.depth} · ${skill.subtopics_count} Unterthemen · ${skill.sources_count || 0} Quellen` }),
        h("div", { class: "sp-muted sp-small", text: `Ergebnis: ${skill.result_label || "Zusammenfassung"} · ${skill.uncertainties_count || 0} Unsicherheiten · ${skill.contradictions_count || 0} Widersprüche` }),
        tags.length ? h("div", {}, tags) : null,
        h("div", { class: "sp-row" }, [
          h("button", { class: "sp-btn", type: "button", text: "Details anzeigen", on: { click: () => { detailSlug = skill.slug; ctx.send({ type: "skill_details", slug: skill.slug }); renderDetails(ctx, null); } } }),
          h("button", {
            class: `sp-btn ${skill.pinned ? "primary" : ""}`, type: "button", text: skill.pinned ? "Kontext aktiv ✓" : "Kontext aktivieren",
            title: "Aktiv: dieses Wissen geht in jede Antwort ein (bis zum Abschalten/Neustart)",
            on: { click: () => ctx.send({ type: "skill_activate", slug: skill.slug, active: !skill.pinned }) },
          }),
          h("button", {
            class: "sp-btn danger", type: "button", text: "Löschen",
            on: { click: () => { if (window.confirm(`Skill „${skill.topic}“ löschen? (landet im Vault unter Skills/.trash)`)) { P.status(line, "Lösche …"); ctx.send({ type: "skill_delete", slug: skill.slug }); } } },
          }),
        ]),
        line,
      ]));
    }
  }

  function renderDetails(ctx, data) {
    if (!refs) return;
    clear(refs.list);
    const back = h("button", { class: "sp-btn", type: "button", text: "← Zurück zur Liste", on: { click: () => { detailSlug = null; renderList(ctx); } } });
    refs.list.appendChild(h("div", { class: "sp-row" }, [back]));
    if (!data) {
      refs.list.appendChild(h("div", { class: "sp-empty", text: "Lade Skill …" }));
      return;
    }
    if (!data.ok) {
      refs.list.appendChild(h("div", { class: "sp-status err", text: "Diesen Skill gibt es nicht mehr." }));
      return;
    }
    const files = data.files || {};
    for (const [name, label] of [["overview.md", "Überblick"], ["details.md", "Details"], ["flashcards.md", "Karteikarten"], ["sources.md", "Quellen"], ["session.md", "Lern-Session"]]) {
      if (!files[name]) continue;
      refs.list.appendChild(P.section(label, [h("div", { class: "sp-pre", text: files[name] })]));
    }
    refs.list.appendChild(h("div", { class: "sp-row" }, [
      h("button", { class: "sp-btn", type: "button", text: "Ordner im Vault öffnen", on: { click: () => ctx.send({ type: "open_vault_folder", path: `Skills/${data.slug}` }) } }),
    ]));
  }

  function skillCard(ctx, data) {
    const concepts = (data.key_concepts || []).slice(0, 6).map((c) => h("span", { class: "sp-chip", text: c }));
    const summary = (data.summary || "").length > 320 ? `${data.summary.slice(0, 320)} …` : data.summary || "";
    const incomplete = (data.incomplete_subtopics || []).length;
    const doubts = [...(data.uncertainties || []), ...(data.contradictions || []).map((c) => `Widerspruch: ${c}`)].slice(0, 5);
    return h("div", { class: "msg skill-card", attrs: { role: "status" } }, [
      h("div", { class: "skill-card-title" }, [P.icon("graduation-cap", { size: 14 }), `Skill erworben: ${data.topic}`]),
      h("div", { class: "sp-muted sp-small", text: `${data.duration_minutes} min${incomplete ? ` · ${incomplete} Unterthema(en) unvollständig` : ""}${data.status === "cancelled" ? " · abgebrochen" : ""} · ${data.result_label || "Zusammenfassung"}` }),
      h("div", { class: "sp-muted sp-small", text: `${data.assessment || "Einschätzung"}: ${ASSESSMENT_TITLE}` }),
      summary ? h("div", { class: "skill-card-text", text: summary }) : null,
      concepts.length ? h("div", {}, concepts) : null,
      doubts.length ? h("div", { class: "sp-small" }, [h("div", { class: "sp-muted", text: "Unsicher:" }), ...doubts.map((d) => h("div", { text: `– ${d}` }))]) : null,
      h("div", { class: "sp-row" }, [h("button", { class: "action-btn", type: "button", text: "Im Skills-Panel öffnen", on: { click: () => ctx.openPanel("skills") } })]),
    ]);
  }

  P.register("skills", {
    title: "Skills",
    subtitle: "Learn Mode: Trinity lernt ein Thema in vorgegebener Zeit",
    messages: ["skills_info", "skill_details", "skill_deleted", "learn_started", "learn_cancelled", "learn_progress", "learn_complete", "learn_failed"],
    open(ctx) {
      const topic = h("input", { class: "sp-input sp-grow", type: "text", attrs: { placeholder: "Neues Thema lernen, z.B. Quantencomputing", "aria-label": "Neues Thema lernen", maxlength: "200" } });
      const slider = h("input", { class: "sp-range", type: "range", attrs: { min: "0", max: String(DURATIONS.length - 1), step: "1", "aria-label": "Lernzeit" } });
      slider.value = "4";
      const durationLabel = h("span", { class: "sp-mono", text: durationText(DURATIONS[4]) });
      slider.addEventListener("input", () => { durationLabel.textContent = durationText(DURATIONS[Number(slider.value)]); });
      const depth = h("select", { class: "sp-select", attrs: { "aria-label": "Tiefe" } }, DEPTHS.map(([v, l]) => h("option", { value: v, text: l })));
      depth.value = "standard";
      const sourceBoxes = SOURCES.map(([value, label]) => {
        const box = h("input", { type: "checkbox", attrs: { "aria-label": `Quelle ${label}` } });
        box.checked = true;
        return { value, box, el: h("label", { class: "sp-check" }, [box, h("span", { text: label })]) };
      });
      const mode = h("select", { class: "sp-select", attrs: { "aria-label": "Betriebsmodell" } }, MODES.map(([v, l]) => h("option", { value: v, text: l })));
      mode.value = "settings";
      const result = h("select", { class: "sp-select", attrs: { "aria-label": "Ergebnis" } }, RESULTS.map(([v, l]) => h("option", { value: v, text: l })));
      result.value = "summary";
      const formLine = h("div", { class: "sp-status" });
      const start = h("button", {
        class: "sp-btn primary", type: "button", text: "Starten",
        on: {
          click: () => {
            const text = topic.value.trim();
            if (!text) return P.status(formLine, "Bitte ein Thema eingeben.", "err");
            const sources = sourceBoxes.filter((s) => s.box.checked).map((s) => s.value);
            if (!sources.length) return P.status(formLine, "Bitte mindestens eine Quelle erlauben.", "err");
            P.status(formLine, "Starte …");
            ctx.send({
              type: "learn_start", topic: text, duration_minutes: DURATIONS[Number(slider.value)], depth: depth.value,
              sources, mode: mode.value, result_type: result.value,
            });
          },
        },
      });
      topic.addEventListener("keydown", (e) => { if (e.key === "Enter") start.click(); });
      const sessionBody = h("div", { class: "sp-list" });
      const sessionSection = P.section("Aktive Lern-Session", [sessionBody]);
      sessionSection.hidden = true;
      const list = h("div", { class: "sp-list" }, [h("div", { class: "sp-empty", text: "Lade Skills …" })]);
      refs = { topic, formLine, session: sessionBody, sessionSection, list, remaining: null };
      ctx.body.append(
        P.section("Neues Thema lernen", [
          h("div", { class: "sp-row" }, [topic]),
          h("div", { class: "sp-row between" }, [h("span", { class: "sp-muted", text: "Zeit" }), durationLabel]),
          slider,
          h("div", { class: "sp-muted sp-small", text: "Erlaubte Quellen" }),
          h("div", { class: "sp-list" }, sourceBoxes.map((s) => s.el)),
          h("div", { class: "sp-row" }, [h("span", { class: "sp-muted", text: "Betriebsmodell" }), mode]),
          h("div", { class: "sp-row" }, [h("span", { class: "sp-muted", text: "Ergebnis" }), result]),
          h("div", { class: "sp-row between" }, [h("div", { class: "sp-row" }, [h("span", { class: "sp-muted", text: "Tiefe" }), depth]), start]),
          h("div", { class: "sp-muted sp-small", text: `Ergebnisse gelten als Einschätzung: ${ASSESSMENT_TITLE}. Ein Lernauftrag gibt keine zusätzlichen Rechte.` }),
          formLine,
        ]),
        sessionSection,
        P.section("Gelernte Skills", [list])
      );
      renderSession(ctx);
      clearInterval(ticker);
      ticker = setInterval(tick, 1000);
      ctx.send({ type: "skills_get" });
    },
    close() {
      clearInterval(ticker);
      ticker = null;
      refs = null;
      detailSlug = null;
    },
    onConnected(ctx) {
      ctx.send({ type: "skills_get" }); // läuft nach einem Neustart noch eine Session? (Punkt am Rail-Button)
    },
    onMessage(data, ctx) {
      const open = ctx.isOpen("skills");
      switch (data.type) {
        case "skills_info":
          skills = Array.isArray(data.skills) ? data.skills : [];
          session = data.active_session || null;
          lastResult = data.last_result || lastResult;
          updateDot();
          if (open) { renderSession(ctx); if (!detailSlug) renderList(ctx); }
          break;
        case "learn_progress":
          session = data;
          updateDot();
          if (open) renderSession(ctx);
          if (!data.active && open) ctx.send({ type: "skills_get" });
          break;
        case "learn_started":
          if (refs) P.status(refs.formLine, data.message || "", data.ok ? "ok" : "err");
          if (data.ok && refs) refs.topic.value = "";
          if (data.session) { session = data.session; updateDot(); if (open) renderSession(ctx); }
          break;
        case "learn_cancelled":
          if (refs) P.status(refs.formLine, data.ok ? "Wird abgebrochen — Teilergebnis wird gespeichert." : "Es läuft gerade keine Lern-Session.", data.ok ? "ok" : "err");
          break;
        case "learn_complete":
          lastResult = data;
          session = null;
          updateDot();
          ctx.appendToTranscript(skillCard(ctx, data));
          if (open) { renderSession(ctx); ctx.send({ type: "skills_get" }); }
          break;
        case "learn_failed":
          session = null;
          updateDot();
          if (refs) P.status(refs.formLine, data.message || "Lernen fehlgeschlagen.", "err");
          if (open) { renderSession(ctx); ctx.send({ type: "skills_get" }); }
          break;
        case "skill_details":
          if (open && detailSlug === data.slug) renderDetails(ctx, data);
          break;
        case "skill_deleted":
          if (refs) P.status(refs.formLine, data.ok ? "Skill gelöscht (Vault: Skills/.trash)." : "Löschen nicht möglich (läuft gerade eine Session dazu?).", data.ok ? "ok" : "err");
          break;
        default:
          break;
      }
    },
  });
})();
