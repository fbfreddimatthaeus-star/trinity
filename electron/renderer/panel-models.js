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
// - 2026-09-25: Abschnitt "Fugu · Jev · Colibri" (WS `fugu_status` ->
//   `fugu_info`): Modus des gelernten Routers (off/shadow/active,
//   `fugu_set_mode`), Trainingsstand + ehrliche Auswertung (`fugu_train`),
//   Rollen des Thinker/Worker/Verifier-Ensembles, Jev-Entscheidungen, Colibri-
//   Status + Hardware-Hinweis + Verbindungstest (`colibri_test`). Läuft ein
//   Fugu-Job ("denk gründlich nach"), zeigt `fugu_progress` eine Zeile im Verlauf.
// - 2026-11-14 (Anhang E.3): Betriebsmodell (nur lesend, Einrichtung) deutlich getrennt von der Routing-Präferenz;
//   „Status je Dienst“ mit drei getrennten Zuständen (erreichbar / eingerichtet / darf), Websuche eingeschlossen;
//   je Aufgabe und Kette Ort, Grund und Rückfall; letzter Verbindungstest bleibt über den Neustart (WS `service_status`).
(() => {
  const P = window.TrinityPanels;
  if (!P) return;
  const { h, clear } = P;

  const MODE_LABELS = {
    local_first: ["Lokal zuerst", "Ollama beantwortet alles; Cloud-Provider springen nur ein, wenn die lokalen Modelle ausfallen."],
    cloud_first: ["Cloud zuerst", "Aktivierte Cloud-Provider antworten zuerst; Ollama ist der Fallback."],
    hybrid: ["Hybrid", "task_types mit eigenem Provider in llm_routing gehen in die Cloud, alles andere lokal."],
  };

  // Betriebsmodell (setup.operating_mode, Zieldatei 4.5) — leer heißt: nie gewählt, Cloud ist dann nicht gesperrt
  const OP_MODES = {
    local: ["Lokal", "on", "Alles bleibt auf diesem PC. Cloud-Anbieter ruhen, auch mit Key."],
    mixed: ["Gemischt", "warn", "Lokal zuerst; einzelne Aufgaben dürfen durch die Datenschleuse in die Cloud."],
    cloud: ["Cloudbasiert", "warn", "Cloud-Anbieter dürfen zuerst antworten — nur durch die Datenschleuse."],
  };
  const NOT_CHOSEN = ["Nicht gewählt", "warn", "Noch nicht festgelegt — Cloud-Anbieter mit Key sind erlaubt, soweit die Datenschleuse sie lässt."];
  const STATE_PARTS = [["reachable", "Erreichbar"], ["configured", "Eingerichtet"], ["capable", "Darf"]];

  const ROUTER_MODES = [
    ["off", "aus"],
    ["shadow", "Schatten — lernt mit, entscheidet nicht"],
    ["active", "aktiv — entscheidet bei hoher Sicherheit"],
  ];
  const PHASES = { start: "startet", thinker: "Thinker plant", worker: "Worker antwortet", verifier: "Verifier prüft", colibri: "großes Modell denkt", deep_plan: "prüft den Speicher", deep_local: "großes lokales Modell antwortet", deep_wait: "wartet, bis das Spiel beendet ist" };
  const JOB_NAMES = { colibri: "Colibri", deep_local: "Deep Local" };

  let refs = null;
  let lastInfo = null;
  let fuguInfo = null;
  let runtimeInfo = null;
  const progressBubbles = new Map();
  // Status-Zeilen überleben das Neuzeichnen nach providers_reload: Meldung je
  // Provider (bzw. "_mode") merken und in die jeweils aktuelle Zeile schreiben.
  const notes = new Map();
  const lines = new Map();
  const testing = new Set();
  const testButtons = new Map();
  // B-a (2026-09-26): Modellliste je Provider (WS `provider_models` -> `provider_models_result`,
  // nur mit gespeichertem Key, kostet keine Tokens) — Vorschläge im Modell-Feld und ein Hinweis,
  // wenn der eingetragene Name nicht angeboten wird (Tippfehler, umbenannt). Gelistet heißt nicht
  // sicher nutzbar (Gemini listet das abgeschaltete gemini-2.5-flash weiter) — das zeigt „Test“.
  const modelLists = new Map();
  const modelFields = new Map();
  function showModelHint(name) {
    const field = modelFields.get(name);
    const data = modelLists.get(name);
    if (!field || !data) return;
    clear(field.list);
    for (const m of data.models || []) field.list.appendChild(h("option", { value: m }));
    if (!data.ok) return P.status(field.hint, data.message || "", "");
    const value = field.input.value.trim();
    if (!value || (data.models || []).includes(value)) {
      P.status(field.hint, `${(data.models || []).length} Modelle beim Anbieter — Vorschläge im Feld, „Test“ prüft das gewählte.`, "");
    } else {
      P.status(field.hint, `„${value}“ bietet ${field.label} nicht an — Namen prüfen.`, "err");
    }
  }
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

  // Eine Aufgabenklasse: Auswahl aus installierten lokalen Modellen und Cloud-Anbietern. Nicht verfügbare Ziele
  // (kein Key, aus, von der Datenschleuse gesperrt) stehen ausgegraut mit Grund da — das Backend prüft dasselbe.
  function taskRow(ctx, c) {
    const select = h("select", { class: "sp-select sp-grow", attrs: { "aria-label": `Modell für ${c.label}` } });
    let found = false;
    for (const o of c.options || []) {
      const opt = h("option", { value: JSON.stringify([o.provider, o.model]), text: o.available ? o.label : `${o.label} — ${o.reason}` });
      opt.disabled = !o.available;
      if (o.provider === c.provider && (o.model === c.model || c.provider !== "ollama")) {
        opt.selected = true;
        found = true;
      }
      select.appendChild(opt);
    }
    if (!found) {
      select.insertBefore(h("option", { value: "", text: `${c.provider} ${c.model || ""} (nicht wählbar)`.trim() }), select.firstChild);
      select.value = "";
    }
    const status = statusLine(`_task_${c.task}`);
    select.addEventListener("change", () => {
      if (!select.value) return;
      const [provider, model] = JSON.parse(select.value);
      note(`_task_${c.task}`, "Speichere …", "");
      ctx.send({ type: "routing_set", task: c.task, provider, model });
    });
    return h("div", { class: "sp-card" }, [
      h("div", { class: "sp-row between" }, [h("span", { class: "sp-card-title", text: c.label }), c.available ? null : P.badge("prüfen", "warn")]),
      select,
      c.note ? h("div", { class: "sp-muted sp-small", text: c.note }) : null,
      c.location ? h("div", { class: "sp-muted sp-small",
        text: `${c.location} · ${c.origin === "eigene" ? "deine Wahl" : "Voreinstellung"} · Rückfall ${c.fallback || "—"}` }) : null,
      status,
    ]);
  }

  // Anhang D.2 / D.10 Schritt 3b: je Klasse der Vordertür eine geordnete Kette; gesperrte Ziele ausgegraut mit Grund
  function chainRow(ctx, c) {
    const chain = (c.chain || []).map((e) => ({ ...e }));
    const list = h("div", { class: "sp-list" });
    const add = h("select", { class: "sp-select sp-grow", attrs: { "aria-label": `Ziel hinzufügen: ${c.label}` } });
    const status = statusLine(`_chain_${c.klass}`);
    const move = (i, step) => {
      const j = i + step;
      if (j < 0 || j >= chain.length) return;
      [chain[i], chain[j]] = [chain[j], chain[i]];
      draw();
    };
    function draw() {
      clear(list);
      chain.forEach((e, i) => {
        const where = e.location ? `[${e.location}] ` : "";
        const text = `${i + 1}. ${where}${e.label || `${e.provider} ${e.model}`}${e.available === false ? ` — ${e.reason || "gesperrt"}` : ""}`;
        list.appendChild(h("div", { class: "sp-row" }, [
          h("span", { class: e.available === false ? "sp-grow sp-muted" : "sp-grow", text }),
          h("button", { class: "sp-btn", type: "button", text: "↑", attrs: { "aria-label": "nach oben" }, on: { click: () => move(i, -1) } }),
          h("button", { class: "sp-btn", type: "button", text: "↓", attrs: { "aria-label": "nach unten" }, on: { click: () => move(i, 1) } }),
          h("button", { class: "sp-btn", type: "button", text: "✕", attrs: { "aria-label": "entfernen" },
            on: { click: () => { chain.splice(i, 1); draw(); } } }),
        ]));
      });
      clear(add);
      add.appendChild(h("option", { value: "", text: "Ziel hinzufügen …" }));
      for (const o of c.options || []) {
        if (chain.some((e) => e.provider === o.provider && e.model === o.model)) continue;
        const opt = h("option", { value: JSON.stringify([o.provider, o.model]), text: o.available ? o.label : `${o.label} — ${o.reason}` });
        opt.disabled = !o.available;
        add.appendChild(opt);
      }
    }
    add.addEventListener("change", () => {
      if (!add.value) return;
      const [provider, model] = JSON.parse(add.value);
      const o = (c.options || []).find((x) => x.provider === provider && x.model === model) || {};
      chain.push({ provider, model, label: o.label, available: true });
      draw();
    });
    const saveBtn = h("button", {
      class: "sp-btn primary", type: "button", text: "Speichern",
      on: { click: () => {
        note(`_chain_${c.klass}`, "Speichere …", "");
        ctx.send({ type: "chain_set", klass: c.klass, chain: chain.map(({ provider, model }) => ({ provider, model })) });
      } },
    });
    draw();
    return h("div", { class: "sp-card" }, [
      h("span", { class: "sp-card-title", text: c.label }),
      c.reason ? h("div", { class: "sp-muted sp-small", text: `Warum: ${c.reason}` }) : null,
      list,
      c.fallback ? h("div", { class: "sp-muted sp-small", text: c.fallback }) : null,
      c.note ? h("div", { class: "sp-muted sp-small", text: `Hinweis: ${c.note}` }) : null,
      h("div", { class: "sp-row" }, [add, saveBtn]),
      status,
    ]);
  }

  // Zieldatei 60.4, Stufe 1.0: lokale Laufzeit nur anzeigen (Runtime, Ressourcen, was zu diesem PC passt).
  // Deep Local (Zieldatei 60, Prototyp 2.x): Plan des eingetragenen großen Modells mit Grenzen (60.5), Start nur per Befehl im Chat
  const FIT_BADGES = { gpu: ["Grafikkarte", "on"], split: ["teilweise Prozessor", "warn"], cpu: ["nur Prozessor", "warn"], too_big: ["zu groß", "err"], unknown: ["nicht prüfbar", "off"] };
  const DEEP_BADGES = { gpu: ["Grafikkarte", "on"], offload: ["Grafik- und Arbeitsspeicher", "warn"], stream: ["lädt von der SSD nach", "warn"], too_big: ["zu groß", "err"], missing: ["nicht installiert", "err"], unsupported: ["kein Textmodell", "err"], unknown: ["nicht prüfbar", "off"] };
  const gb = (v) => (v == null ? "?" : `${Number(v).toLocaleString("de-DE", { maximumFractionDigits: 1 })} GB`);
  function renderRuntime() {
    if (!refs || !refs.runtime || !runtimeInfo) return;
    const el = refs.runtime;
    const r = runtimeInfo;
    clear(el);
    if (r.enabled === false) return el.appendChild(h("div", { class: "sp-empty", text: "Ausgeschaltet (local_runtime.enabled)." }));
    const res = r.resources || {};
    el.append(
      h("div", { class: "sp-row between" }, [h("span", { text: `Runtime: ${r.label || r.adapter}${r.version ? ` ${r.version}` : ""}` }), P.badge(r.reachable ? "erreichbar" : "nicht erreichbar", r.reachable ? "on" : "err")]),
      h("div", { class: "sp-muted sp-small", text: `Grafikkarte: ${(res.gpus || []).map((g) => (g.vram_gb ? `${g.name} (${gb(g.vram_gb)})` : g.name)).join(", ") || "keine erkannt"}` }),
      h("div", { class: "sp-muted sp-small", text: `Grafikspeicher ${gb(res.vram_used_gb)} von ${gb(res.vram_gb)} belegt · Arbeitsspeicher ${gb(res.ram_used_gb)} von ${gb(res.ram_gb)} · frei auf der Festplatte ${gb(res.disk_free_gb)}` })
    );
    const models = r.models || [];
    if (!models.length) el.appendChild(h("div", { class: "sp-empty", text: r.reachable ? "Keine Modelle installiert." : `${r.label || "Runtime"} läuft nicht, keine Modelle lesbar.` }));
    for (const m of models) {
      const [label, kind] = FIT_BADGES[m.fit] || FIT_BADGES.unknown;
      const meta = [gb(m.size_gb), m.parameters, m.quantization].filter(Boolean).join(" · ");
      el.appendChild(h("div", { class: "sp-card" }, [
        h("div", { class: "sp-row between" }, [h("span", { class: "sp-card-title sp-grow", text: m.name }), P.badge(label, kind)]),
        h("div", { class: "sp-muted sp-small", text: m.fit === "gpu" ? meta : `${meta}: ${m.fit_text}` }),
      ]));
    }
    const loaded = r.loaded || [];
    el.append(
      h("div", { class: "sp-muted sp-small", text: loaded.length ? `Geladen: ${loaded.map((m) => `${m.name} (${m.gpu_share == null ? "?" : Math.round(m.gpu_share * 100)} % im Grafikspeicher)`).join(", ")}` : "Gerade ist kein Modell geladen." })
    );
    const deep = r.deep_local || {};
    const [deepLabel, deepKind] = deep.plan ? DEEP_BADGES[deep.plan.mode] || DEEP_BADGES.unknown : [deep.enabled ? "kein Modell" : "aus", "off"];
    el.appendChild(h("div", { class: "sp-card" }, [
      h("div", { class: "sp-row between" }, [h("span", { class: "sp-card-title sp-grow", text: "Deep Local (Prototyp)" }), P.badge(deepLabel, deepKind)]),
      h("div", { class: "sp-muted sp-small", text: deep.text || "" }),
      deep.plan && ["gpu", "offload", "stream"].includes(deep.plan.mode) ? h("div", { class: "sp-muted sp-small", text: "Starten im Chat: „Mit Deep Local: …“. Geschwindigkeit ist eine Schätzung; ein Spiel hat Vorrang." }) : null,
    ]));
  }

  // Betriebsmodell: nur lesend — gewählt wird es in der Einrichtung, nicht hier (keine zweite Stelle für dieselbe Sache)
  function renderOpMode(info) {
    clear(refs.opmode);
    const [label, kind, text] = OP_MODES[info.operating_mode] || NOT_CHOSEN;
    refs.opmode.append(
      h("div", { class: "sp-row between" }, [h("span", { text: "Betriebsmodell" }), P.badge(label, kind)]),
      h("div", { class: "sp-muted sp-small", text }),
      h("div", { class: "sp-muted sp-small", text: "Ändern über die Einrichtung (Setup-Assistent). Die Routing-Präferenz darunter gilt nur innerhalb dieses Rahmens." })
    );
  }

  // Je Dienst drei getrennte Zustände (E.3): erreichbar? eingerichtet? was darf er? — ok null heißt „unbekannt“, nicht kaputt
  function renderServices() {
    if (!refs || !refs.services || !lastInfo) return;
    clear(refs.services);
    const services = lastInfo.services || [];
    if (!services.length) return refs.services.appendChild(h("div", { class: "sp-empty", text: "Kein Dienststatus vom Backend." }));
    for (const s of services) {
      refs.services.appendChild(h("div", { class: "sp-card" }, [
        h("span", { class: "sp-card-title", text: s.label || s.name }),
        ...STATE_PARTS.map(([part, title]) => {
          const st = s[part] || {};
          return h("div", { class: "sp-row" }, [
            // rot nur „nicht erreichbar“; nicht eingerichtet / nicht erlaubt ist ein Zustand, kein Fehler (gelb)
            P.badge(title, st.ok === true ? "on" : st.ok === false ? (part === "reachable" ? "err" : "warn") : "off"),
            h("span", { class: "sp-muted sp-small sp-grow", text: st.text || "—" }),
          ]);
        }),
      ]));
    }
  }

  function render(ctx) {
    if (!refs || !lastInfo) return;
    const info = lastInfo;

    renderOpMode(info);
    renderServices();

    // --- Routing-Präferenz (innerhalb des Betriebsmodells) ---
    clear(refs.mode);
    const select = h("select", { class: "sp-select", attrs: { "aria-label": "Routing-Präferenz" } },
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

    // --- Modell je Aufgabe (Zieldatei 7.1 Kriterium 4, 2026-11-07) ---
    clear(refs.tasks);
    for (const c of info.task_routing || []) refs.tasks.appendChild(taskRow(ctx, c));

    // --- Hierarchie der Vordertür (Anhang D.2, D.10 Schritt 3b) ---
    clear(refs.chains);
    for (const c of info.chains || []) refs.chains.appendChild(chainRow(ctx, c));

    // --- Lokal ---
    clear(refs.local);
    const local = info.local || {};
    const reach = local.reachable;
    refs.local.append(
      h("div", { class: "sp-row between" }, [
        h("span", { text: "Ollama" }),
        P.h("span", { class: `sp-badge ${reach === true ? "on" : reach === false ? "err" : ""}`, text: reach === true ? "erreichbar" : reach === false ? "nicht erreichbar" : "wird geprüft" }),
      ]),
      h("div", { class: "sp-muted sp-small", text: `Installiert: ${(local.models || []).join(", ") || "—"}` }),
      h("div", { class: "sp-muted sp-small", text: `Claude (klassischer Pfad): ${info.claude_configured ? "Key aktiv" : "kein Key"}` }),
      ...roleRows(ctx, local)
    );
    for (const key of Object.keys(OPTIONAL_MODELS)) {
      if (local[key] && local[key].model) refs.local.append(...modelRows(ctx, key, local[key]));
    }
    refs.local.append(...catalogRows(ctx, local));

    // --- Provider ---
    clear(refs.providers);
    for (const p of info.providers || []) refs.providers.appendChild(providerCard(ctx, p));
  }

  // 2026-11-17 (Nutzer-Auftrag): jedes installierte Modell einer Rolle zuweisen (WS `model_assign` — das Backend fragt
  // Ollama, ob das Modell die Rolle kann) und jedes Ollama-Modell laden (Auswahl-Liste oder freier Name).
  const ROLES = [["primary", "Hauptmodell"], ["fallback", "Rückfall"], ["code", "Code"], ["vision", "Bilder"]];
  // Ollama nennt Modelle ohne Tag „name:latest“
  const sameModel = (a, b) => a === b || `${a}:latest` === b || a === `${b}:latest`;
  function roleRows(ctx, local) {
    const installed = local.models || [];
    return ROLES.filter(([role]) => role !== "vision" || local.vision).map(([role, label]) => {
      const current = (role === "vision" ? local.vision.model : local[role]) || "";
      const select = h("select", { class: "sp-select sp-grow", attrs: { "aria-label": `${label}-Modell` } });
      const match = installed.find((m) => sameModel(m, current));
      if (!match) select.appendChild(h("option", { value: "", text: current ? `${current} (nicht installiert)` : "— wählen —" }));
      for (const m of installed) select.appendChild(h("option", { value: m, text: m }));
      select.value = match || "";
      select.addEventListener("change", () => {
        if (!select.value) return;
        note(`_assign_${role}`, "Prüfe und speichere …", "");
        ctx.send({ type: "model_assign", role, model: select.value });
      });
      return h("div", {}, [h("div", { class: "sp-row" }, [h("span", { text: label }), select]), statusLine(`_assign_${role}`)]);
    });
  }

  const pullingNames = new Set();   // laufende Downloads aus der Auswahl-Liste oder dem freien Namensfeld
  function startPull(ctx, model) {
    pullingNames.add(model);
    note("_catalog", `${model}: Download startet …`, "");
    ctx.send({ type: "model_pull", model });
  }
  function catalogRows(ctx, local) {
    const list = h("div", { class: "sp-list" });
    for (const m of local.catalog || []) {
      if (m.installed) continue;
      const busy = pullingNames.has(m.name);
      const button = h("button", { class: "sp-btn", type: "button", text: busy ? "Lädt …" : `Laden (ca. ${m.size_gb} GB)`,
        on: { click: (event) => { event.currentTarget.disabled = true; startPull(ctx, m.name); } } });
      button.disabled = busy;
      list.appendChild(h("div", { class: "sp-row between" }, [
        h("span", { class: "sp-small", text: `${m.name} — ${m.why}${m.too_big ? " · größer als dein Speicher: laden geht, zuweisen nicht" : ""}${m.no_space ? " · zu wenig freier Platz auf der Festplatte" : ""}` }),
        button,
      ]));
    }
    const input = h("input", { class: "sp-input sp-grow", type: "text",
      attrs: { "aria-label": "Anderes Modell von ollama.com", placeholder: "anderer Name, z. B. qwen3:4b", spellcheck: "false", maxlength: "100" } });
    const free = h("button", { class: "sp-btn", type: "button", text: "Laden",
      on: { click: () => { const name = input.value.trim(); if (name) startPull(ctx, name); } } });
    return [
      h("details", { class: "goal-more" }, [
        h("summary", { text: "Weitere Modelle laden" }),
        h("div", { class: "sp-muted sp-small", text: "Jedes Modell von ollama.com/library. Danach oben einer Rolle zuweisen." }),
        list,
        h("div", { class: "sp-row" }, [input, free]),
      ]),
      statusLine("_catalog"),
    ];
  }

  // Optionale lokale Modelle (2026-11-11, Eigenbau vor Fremddienst 5.6) auf Knopfdruck laden (WS `model_pull`): das
  // Bildmodell und das Embedding-Modell für Code-Wissen und Erinnerung.
  const OPTIONAL_MODELS = {
    vision: ["Bild-Analyse lokal",
      "Bilder und Screenshots bleiben auf diesem PC. Gemini nur, wenn das lokale Modell ausfällt oder verweigert.",
      "Ohne dieses Modell gehen Bilder bereinigt an Gemini (falls eingerichtet). Mit ihm bleiben sie auf diesem PC."],
    embedding: ["Gedächtnis-Suche lokal",
      "Code-Wissen und Erinnerung an frühere Tage suchen auf diesem PC.",
      "Ohne dieses Modell kennt Trinity ihren eigenen Code nicht und erinnert sich nicht an frühere Tage."],
  };
  const pulling = new Set();
  function modelRows(ctx, key, v) {
    const [label, have, missing] = OPTIONAL_MODELS[key];
    const action = v.installed
      ? P.h("span", { class: "sp-badge on", text: "installiert" })
      : h("button", {
        class: "sp-btn", type: "button", text: pulling.has(key) ? "Lädt …" : `Laden (ca. ${v.size_gb || "?"} GB)`,
        on: { click: (event) => {
          pulling.add(key);
          event.currentTarget.disabled = true;
          event.currentTarget.textContent = "Lädt …";
          note(`_model_${key}`, "Download startet …", "");
          ctx.send({ type: "model_pull", model: v.model });
        } },
      });
    if (!v.installed && pulling.has(key)) action.disabled = true;
    const rows = [
      h("div", { class: "sp-row between" }, [h("span", { text: `${label} (${v.model})` }), action]),
      h("div", { class: "sp-muted sp-small", text: v.installed ? have : missing }),
    ];
    // 2026-11-11: ein besseres Modell ist empfohlen (Bilder: qwen3-vl:8b, gemessen 3/3 statt 1/3) — wechseln oder laden
    const rec = v.recommended;
    if (rec && rec.model) {
      const switchBtn = h("button", {
        class: "sp-btn", type: "button",
        text: rec.installed ? `Auf ${rec.model} wechseln` : `${rec.model} laden (ca. ${rec.size_gb || "?"} GB)`,
        on: { click: (event) => {
          event.currentTarget.disabled = true;
          if (rec.installed) return ctx.send({ type: "model_assign", role: "vision", model: rec.model });
          pulling.add(key);
          note(`_model_${key}`, "Download startet …", "");
          ctx.send({ type: "model_pull", model: rec.model });
        } },
      });
      if (!rec.installed && pulling.has(key)) switchBtn.disabled = true;
      rows.push(h("div", { class: "sp-row between" }, [
        h("span", { class: "sp-muted sp-small", text: `Besser: ${rec.model} — las in Tests Text, Formen und Screenshots richtig.` }),
        switchBtn,
      ]));
    }
    rows.push(statusLine(`_model_${key}`));
    return rows;
  }

  function providerCard(ctx, p) {
    const resultLine = statusLine(p.name);
    const t = p.last_test;   // letzter Verbindungstest, auch nach Neustart (nur Zustand, nie die Antwort)
    if (t && t.at && !notes.has(p.name)) {
      P.status(resultLine, `Letzter Test ${t.ok ? "ok" : `fehlgeschlagen${t.kind ? ` (${t.kind})` : ""}`} · ${P.formatDate(t.at)}`, t.ok ? "ok" : "err");
    }
    const enabled = P.switchInput(p.enabled, () => {}, `${p.label} aktivieren`);
    const listId = `sp-models-${p.name}`;
    const model = h("input", { class: "sp-input sp-grow", type: "text", value: p.default_model || "", attrs: { "aria-label": `${p.label} Standardmodell`, spellcheck: "false", list: listId } });
    const modelList = h("datalist", { attrs: { id: listId } });
    const modelHint = h("div", { class: "sp-status" });
    modelFields.set(p.name, { input: model, list: modelList, hint: modelHint, label: p.label });
    model.addEventListener("input", () => showModelHint(p.name));
    if (modelLists.has(p.name)) showModelHint(p.name);
    else if (p.key_set && p.sdk_available) ctx.send({ type: "provider_models", provider: p.name });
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
      p.quota_paused_until ? P.badge(`Tageslimit — Pause bis ${p.quota_paused_until}`, "warn") : null,
    ]);
    return h("div", { class: "sp-card" }, [
      h("div", { class: "sp-row between" }, [h("div", { class: "sp-card-title", text: p.label }), h("div", { class: "sp-row" }, [h("span", { class: "sp-muted sp-small", text: "aktiv" }), enabled.el])]),
      badges,
      h("div", { class: "sp-row" }, [h("span", { class: "sp-muted sp-small", text: "Modell" }), model, modelList]),
      p.key_set ? modelHint : null,   // ohne Key keine Liste — keine leere Zeile
      h("div", { class: "sp-row" }, [key, show]),
      h("div", { class: "sp-row" }, [saveBtn, testBtn, removeBtn]),
      resultLine,
    ]);
  }

  function renderFugu(ctx) {
    if (!refs || !refs.fugu) return;
    clear(refs.fugu);
    if (!fuguInfo) {
      refs.fugu.appendChild(h("div", { class: "sp-empty", text: "Lade Status …" }));
      return;
    }
    const router = fuguInfo.router || {};
    const coord = fuguInfo.coordinator || {};
    const jev = fuguInfo.decisions || {};
    const colibri = fuguInfo.colibri || {};

    const select = h("select", { class: "sp-select", attrs: { "aria-label": "Modus des gelernten Routers" } },
      ROUTER_MODES.map(([v, l]) => h("option", { value: v, text: l })));
    select.value = router.mode || "shadow";
    const apply = h("button", { class: "sp-btn primary", type: "button", text: "Übernehmen", on: {
      click: () => { note("_fugu", "Speichere …"); ctx.send({ type: "fugu_set_mode", mode: select.value }); },
    } });
    const train = h("button", { class: "sp-btn", type: "button", text: "Jetzt trainieren", on: {
      click: () => { note("_fugu", "Trainiere …"); ctx.send({ type: "fugu_train" }); },
    } });
    const arms = Object.entries(router.arms || {}).map(([name, a]) => h("li", {
      class: "sp-small", text: `${name}: ${a.samples} Beispiele · Ø Qualität ${Math.round((a.mean_reward || 0) * 100)} %`,
    }));
    const ev = router.evaluation || {};
    const evalText = ev.mae !== undefined
      ? `Kontrolle (letzte 20 % der Daten): Fehler ${ev.mae} statt ${ev.baseline_mae} ohne Modell`
      : (ev.note || "noch keine Auswertung");
    const d = router.decisions || {};
    const roles = coord.roles || {};
    const bg = coord.background_eval || {};
    const stats = jev.stats || {};
    // Nur Elemente anhängen: append(null) schreibt den Text "null" ins Panel (CDP-Check
    // 2026-09-26, sichtbar solange kein Fugu-Job läuft) — h() filtert null, append nicht.
    refs.fugu.append(...[
      h("div", { class: "sp-card-title", text: "Gelernter Router (Fugu)" }),
      h("div", { class: "sp-row" }, [select, apply, train]),
      h("div", { class: "sp-row" }, [
        P.badge(router.ready ? "genug Daten" : "sammelt Daten", router.ready ? "on" : "warn"),
        P.badge(`${router.samples || 0} Beispiele`, "cyan"),
      ]),
      arms.length ? h("ul", { class: "sp-list" }, arms) : h("div", { class: "sp-muted sp-small", text: "Noch keine Trainingsdaten." }),
      h("div", { class: "sp-muted sp-small", text: evalText }),
      h("div", { class: "sp-muted sp-small", text: `Entscheidungen: ${d.shadow_agree || 0}× einig mit llm_routing, ${d.shadow_disagree || 0}× anderer Meinung, ${d.acted || 0}× selbst geroutet` }),
      statusLine("_fugu"),
      h("div", { class: "sp-card-title", text: "Mehrere Modelle („denk gründlich nach“)" }),
      h("div", { class: "sp-muted sp-small", text: `Thinker ${roles.thinker || "?"} · Worker ${roles.worker || "?"} · Verifier ${roles.verifier || "?"}` }),
      h("div", { class: "sp-muted sp-small", text: bg.enabled
        ? `Hintergrund-Vergleiche: an (${bg.today}/${bg.max_per_day} heute)`
        : "Hintergrund-Vergleiche: aus (Settings-Panel oder fugu.background_eval.enabled)" }),
      coord.job ? P.badge(`läuft: ${PHASES[coord.job.phase] || coord.job.phase}`, "cyan") : null,
      h("div", { class: "sp-card-title", text: "Jev-Entscheidungen" }),
      h("div", { class: "sp-muted sp-small", text: `Modell ${jev.decision_model || "?"} · ${stats.choose || 0} Entscheidungen (${stats.choose_fallback || 0} ohne Ergebnis) · ${stats.structured || 0} strukturierte Antworten` }),
      colibriBlock(ctx, colibri),
    ].filter(Boolean));
  }

  function colibriBlock(ctx, c) {
    const hw = c.hardware || {};
    const hwText = hw.needs_disk_gb && hw.local_server
      ? `${hw.model}: braucht ~${hw.needs_disk_gb} GB SSD und mind. ${hw.needs_ram_gb} GB RAM — hier ${hw.ram_total_gb ?? "?"} GB RAM, ${hw.disk_free_gb ?? "?"} GB frei`
      : "Server auf einem anderen Rechner (colibri.base_url) — dort entscheidet die Hardware.";
    const test = h("button", { class: "sp-btn", type: "button", text: "Verbindung testen", on: {
      click: () => { note("_colibri", "Teste … (bei GLM-5.2 kann das Minuten dauern)"); ctx.send({ type: "colibri_test" }); },
    } });
    return h("div", { class: "sp-list" }, [
      h("div", { class: "sp-row between" }, [
        h("span", { class: "sp-card-title", text: `Colibri (${c.model || "glm-5.2"})` }),
        P.badge(!c.enabled ? "deaktiviert" : c.reachable ? "erreichbar" : "nicht erreichbar", !c.enabled ? "off" : c.reachable ? "on" : "err"),
      ]),
      h("div", { class: "sp-muted sp-small", text: `${c.base_url || ""} · erlaubt für: ${(c.allowed_task_types || []).join(", ") || "—"}` }),
      h("div", { class: hw.verdict === "zu_klein" ? "sp-status err" : "sp-muted sp-small", text: hwText }),
      c.enabled ? h("div", { class: "sp-row" }, [test]) : h("div", { class: "sp-muted sp-small", text: "Einschalten über colibri.enabled in config/settings.json (siehe README)." }),
      statusLine("_colibri"),
    ]);
  }

  function showProgress(ctx, data) {
    let bubble = progressBubbles.get(data.id);
    if (!bubble) {
      bubble = h("div", { class: "msg system fugu-progress", attrs: { role: "status" } });
      progressBubbles.set(data.id, bubble);
      ctx.appendToTranscript(bubble);
    }
    const model = data.model ? ` (${data.model})` : "";
    const round = data.round && data.round > 1 ? ` · Runde ${data.round}` : "";
    bubble.textContent = `${JOB_NAMES[data.mode] || "Fugu"}: ${PHASES[data.phase] || data.phase}${model}${round} …`;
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
      // Anhang D.2: „Cloud zuerst“ nur nach ausdrücklicher Zustimmung — der Text nennt den Anbieter (aus der Schleuse)
      if (result && result.needsConsent && window.confirm(`${result.consentText}\n\nCloud zuerst einschalten?`)) {
        result = await ctx.api.saveProviderSettings({ ...patch, cloud_consent: true });
      }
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

  let budgetPricesInfo = null;
  const ramProfileState = { profile: "compact_7b", auto_fallback: true };

  function renderRamBudget(ctx) {
    if (!refs?.ramBudget) return;
    clear(refs.ramBudget);
    const bp = budgetPricesInfo || {};
    const limitVal = bp.daily_limit_usd ?? 2.0;
    const prices = bp.prices || {};
    const templates = bp.templates || {};
    const profileVal = ramProfileState.profile || "compact_7b";
    const autoFbVal = ramProfileState.auto_fallback !== false;

    const profSelect = h("select", { class: "sp-select", attrs: { "aria-label": "Lokales Modell-Profil" } }, [
      h("option", { value: "compact_7b", text: "Kompakt (7B, sparsamer RAM)" }),
      h("option", { value: "standard_14b", text: "Standard (14B, höhere Qualität)" }),
      h("option", { value: "custom", text: "Eigene Modellwahl" }),
    ]);
    profSelect.value = profileVal;
    profSelect.addEventListener("change", () => {
      ramProfileState.profile = profSelect.value;
      ctx.send({ type: "settings_update", key: "local_llm.model_profile", value: profSelect.value });
    });

    const fbCheck = h("input", { type: "checkbox", attrs: { "aria-label": "Automatischer RAM-Fallback" } });
    fbCheck.checked = autoFbVal;
    fbCheck.addEventListener("change", () => {
      ramProfileState.auto_fallback = fbCheck.checked;
      ctx.send({ type: "settings_update", key: "memory_guard.auto_fallback", value: fbCheck.checked });
    });

    const limitInput = h("input", {
      class: "sp-input", type: "number", value: String(limitVal),
      attrs: { "aria-label": "Tagesbudget USD", min: "0", max: "500", step: "0.5" },
    });
    const limitBtn = h("button", {
      class: "sp-btn", type: "button", text: "Budget speichern",
      on: { click: () => ctx.send({ type: "settings_update", key: "budget.daily_limit_usd", value: Number(limitInput.value) }) },
    });

    const tplSelect = h("select", { class: "sp-select", attrs: { "aria-label": "Preisvorlage" } }, [
      h("option", { value: "", text: "Vorlage wählen …" }),
      ...Object.entries(templates).map(([k, t]) => h("option", { value: k, text: t.label || k })),
    ]);
    const provInput = h("input", { class: "sp-input", type: "text", attrs: { placeholder: "Anbieter (z. B. openai)", "aria-label": "Anbieter" } });
    const inInput = h("input", { class: "sp-input", type: "number", value: "0", attrs: { min: "0", max: "1000", step: "0.01", "aria-label": "Input USD / 1M" } });
    const outInput = h("input", { class: "sp-input", type: "number", value: "0", attrs: { min: "0", max: "1000", step: "0.01", "aria-label": "Output USD / 1M" } });
    tplSelect.addEventListener("change", () => {
      const t = templates[tplSelect.value];
      if (!t) return;
      provInput.value = t.provider || "";
      inInput.value = String(t.input_per_1m ?? 0);
      outInput.value = String(t.output_per_1m ?? 0);
    });
    const addPriceBtn = h("button", {
      class: "sp-btn", type: "button", text: "Preis übernehmen",
      on: {
        click: () => {
          const prov = provInput.value.trim().toLowerCase();
          if (!prov) return note("_budget_prices", "Bitte Anbietername angeben.", "err");
          const next = { ...prices, [prov]: { input_per_1m: Number(inInput.value), output_per_1m: Number(outInput.value) } };
          ctx.send({ type: "budget_prices_update", prices: next });
        },
      },
    });

    const priceRows = Object.entries(prices).map(([prov, p]) =>
      h("div", { class: "sp-row between" }, [
        h("span", { class: "sp-mono", text: `${prov}: $${p?.input_per_1m ?? 0} in / $${p?.output_per_1m ?? 0} out (je 1M)` }),
        h("button", {
          class: "sp-btn", type: "button", text: "Entfernen",
          on: {
            click: () => {
              const next = { ...prices };
              delete next[prov];
              ctx.send({ type: "budget_prices_update", prices: next });
            },
          },
        }),
      ])
    );

    const statusLine = h("div", { class: "sp-status" });
    lines.set("_budget_prices", statusLine);

    refs.ramBudget.append(
      h("div", { class: "sp-card" }, [
        h("div", { class: "sp-row between" }, [h("span", { text: "Modell-Profil (RAM)" }), profSelect]),
        h("label", { class: "sp-check" }, [fbCheck, h("span", { text: "Automatischer RAM-Fallback auf 7B mit Hinweis im HUD" })]),
        h("div", { class: "sp-row between" }, [h("span", { text: "Tagesbudget (USD)" }), h("div", { class: "sp-row" }, [limitInput, limitBtn])]),
      ]),
      h("div", { class: "sp-card" }, [
        h("div", { class: "sp-card-title", text: "Anbieterpreise (USD je 1M Tokens)" }),
        h("div", { class: "sp-row" }, [tplSelect]),
        h("div", { class: "sp-row" }, [provInput, inInput, outInput, addPriceBtn]),
        ...(priceRows.length ? priceRows : [h("div", { class: "sp-empty", text: "Noch keine Anbieterpreise hinterlegt." })]),
        statusLine,
      ])
    );
  }

  P.register("models", {
    title: "Models",
    subtitle: "Lokale Modelle, Cloud-Provider und Routing",
    messages: ["budget_prices_info", "budget_prices_saved", "settings_info", "settings_saved", "providers_info", "provider_test_result", "service_status", "provider_models_result", "fugu_info", "fugu_mode_saved", "colibri_test_result", "fugu_progress", "fugu_result", "routing_saved", "chain_saved", "runtime_info", "model_pull_started", "model_pull_progress", "model_pull_done", "model_assigned"],
    open(ctx) {
      const mode = h("div", { class: "sp-list" });
      const local = h("div", { class: "sp-list" });
      const providers = h("div", { class: "sp-list" }, [h("div", { class: "sp-empty", text: "Lade Provider …" })]);
      const fugu = h("div", { class: "sp-list" });
      const ramBudget = h("div", { class: "sp-list" });
      const tasks = h("div", { class: "sp-list" });
      const chains = h("div", { class: "sp-list" });
      const opmode = h("div", { class: "sp-list" });
      const services = h("div", { class: "sp-list" }, [h("div", { class: "sp-empty", text: "Lade Status …" })]);
      const runtime = h("div", { class: "sp-list" }, [h("div", { class: "sp-empty", text: "Lade Laufzeit …" })]);
      refs = { opmode, mode, services, tasks, chains, local, runtime, providers, fugu, ramBudget };
      ctx.body.append(
        P.section("Betriebsmodell", [opmode]),
        P.section("Routing-Präferenz", [mode]),
        P.section("Status je Dienst", [services]),
        P.section("Modell-Profil, RAM-Schutz & Budget", [ramBudget]),
        P.section("Modell je Aufgabe", [
          h("div", { class: "sp-muted sp-small", text: "Lokal bleibt alles auf dem PC. Cloud-Anbieter nur mit Key und nur, wenn die Datenschleuse den Weg für diese Aufgabe erlaubt." }),
          tasks,
        ]),
        P.section("Hierarchie (Sekretär)", [
          h("div", { class: "sp-muted sp-small", text: "Wer eine Aufgabe bekommt, der Reihe nach: fällt das erste Ziel aus, übernimmt das nächste. Nur freigegebene Ziele; Gespräch und Persönliches bleiben immer auf dem PC." }),
          chains,
        ]),
        P.section("Lokal (Ollama)", [local]),
        P.section("Lokale Laufzeit", [runtime]),
        P.section("Cloud-Provider", [
          h("div", { class: "sp-muted sp-small", text: "Keys liegen geschützt in der Windows-Anmeldeinformationsverwaltung (nie in Git, nie im Klartext in settings.json) und werden nie angezeigt." }),
          providers,
        ]),
        P.section("Fugu · Jev · Colibri", [fugu])
      );
      renderFugu(ctx);
      renderRamBudget(ctx);
      ctx.send({ type: "providers_get" });
      ctx.send({ type: "fugu_status" });
      ctx.send({ type: "runtime_get" });
      ctx.send({ type: "budget_prices_get" });
      ctx.send({ type: "settings_get" });
    },
    close() {
      refs = null;
      runtimeInfo = null;
      lines.clear();
      modelFields.clear();
    },
    onMessage(data, ctx) {
      if (data.type === "providers_info") {
        lastInfo = data;
        modelLists.clear();   // nach Speichern/Neuladen: Key oder Modell kann sich geändert haben
        if (ctx.isOpen("models")) render(ctx);
        return;
      }
      if (data.type === "budget_prices_info") {
        budgetPricesInfo = data;
        if (ctx.isOpen("models")) renderRamBudget(ctx);
        return;
      }
      if (data.type === "budget_prices_saved") {
        if (data.ok && budgetPricesInfo) budgetPricesInfo.prices = data.prices || {};
        if (ctx.isOpen("models")) renderRamBudget(ctx);
        note("_budget_prices", data.message || (data.ok ? "Gespeichert." : "Fehler."), data.ok ? "ok" : "err");
        return;
      }
      if (data.type === "settings_info") {
        for (const item of data.settings || []) {
          if (item.key === "local_llm.model_profile") ramProfileState.profile = item.value || "compact_7b";
          if (item.key === "memory_guard.auto_fallback") ramProfileState.auto_fallback = item.value !== false;
        }
        if (ctx.isOpen("models")) renderRamBudget(ctx);
        return;
      }
      if (data.type === "settings_saved") {
        if (data.key === "local_llm.model_profile" || data.key === "memory_guard.auto_fallback" || data.key === "budget.daily_limit_usd") {
          note("_budget_prices", data.message || (data.ok ? "Gespeichert." : "Fehler."), data.ok ? "ok" : "err");
        }
        return;
      }
      if (data.type === "runtime_info") {
        runtimeInfo = data;
        renderRuntime();
        return;
      }
      if (data.type === "service_status") {
        // nach einem Test: nur die Statuskarten neu, kein volles Neuzeichnen (getippte Keys bleiben stehen)
        if (!Array.isArray(data.services)) return;   // Display-Ampel (alle 25 s, ohne Liste) leerte sonst die Karten
        if (lastInfo) lastInfo.services = data.services;
        renderServices();
        return;
      }
      if (data.type === "model_assigned") {
        note(`_assign_${data.role}`, data.message || (data.ok ? "Gespeichert." : "Nicht zugewiesen."), data.ok ? "ok" : "err");
        return;   // providers_info folgt und zeichnet die Auswahl neu
      }
      if (data.type && data.type.startsWith("model_pull_") && pullingNames.has(data.model)) {
        if (data.type === "model_pull_progress") {
          note("_catalog", `${data.model}: lädt … ${Math.round((Number(data.fraction) || 0) * 100)} %`, "");
        } else if (data.type === "model_pull_done") {
          pullingNames.delete(data.model);
          note("_catalog", `${data.model}: ${data.message || (data.ok ? "geladen." : "Download fehlgeschlagen.")}`, data.ok ? "ok" : "err");
          ctx.send({ type: "providers_get" });   // neu zeichnen: Modell in den Rollen wählbar
          ctx.send({ type: "runtime_get" });     // neues Modell mit Einschätzung in „Lokale Laufzeit“
        }
        return;
      }
      if (data.type && data.type.startsWith("model_pull_")) {
        const local = (lastInfo && lastInfo.local) || {};
        const key = Object.keys(OPTIONAL_MODELS).find((k) => local[k] && (local[k].model === data.model
          || (local[k].recommended && local[k].recommended.model === data.model)));
        if (!key) return;   // andere Downloads gehören dem Setup
        if (data.type === "model_pull_progress") {
          note(`_model_${key}`, `Lädt … ${Math.round((Number(data.fraction) || 0) * 100)} %`, "");
        } else if (data.type === "model_pull_done") {
          pulling.delete(key);
          note(`_model_${key}`, data.message || (data.ok ? "Geladen." : "Download fehlgeschlagen."), data.ok ? "ok" : "err");
          ctx.send({ type: "providers_get" });   // neu zeichnen: installiert bzw. Knopf wieder frei
        }
        return;
      }
      if (data.type === "chain_saved") {
        note(`_chain_${data.klass}`, data.message || (data.ok ? "Gespeichert." : "Nicht gespeichert."), data.ok ? "ok" : "err");
        return;
      }
      if (data.type === "routing_saved") {
        note(`_task_${data.task}`, data.message || (data.ok ? "Gespeichert." : "Nicht gespeichert."), data.ok ? "ok" : "err");
        return;
      }
      if (data.type === "provider_models_result") {
        modelLists.set(data.provider, data);
        showModelHint(data.provider);
        return;
      }
      if (data.type === "fugu_info") {
        fuguInfo = data;
        if (ctx.isOpen("models")) renderFugu(ctx);
        return;
      }
      if (data.type === "fugu_mode_saved") {
        note("_fugu", data.ok ? `Modus gespeichert: ${data.mode}` : (data.message || "Speichern fehlgeschlagen."), data.ok ? "ok" : "err");
        return;
      }
      if (data.type === "colibri_test_result") {
        note("_colibri", data.message || (data.ok ? "OK" : "Fehlgeschlagen"), data.ok ? "ok" : "err");
        return;
      }
      if (data.type === "fugu_progress") {
        showProgress(ctx, data);
        return;
      }
      if (data.type === "fugu_result") {
        const bubble = progressBubbles.get(data.id);
        if (bubble) bubble.remove();
        progressBubbles.delete(data.id);
        if (ctx.isOpen("models")) ctx.send({ type: "fugu_status" });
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
