"use strict";

// Seiten-Panels der linken Leiste (Nutzer-Auftrag 2026-09-23, Aufgabe 1).
//
// Jeder Rail-Button mit `data-panel="<id>"` öffnet das gleichnamige Panel in
// #side-panel; ein zweiter Klick (oder ✕/Escape) schließt es. Der Button des
// offenen Panels bekommt `.active` (Text + Akzentpunkt) und aria-pressed.
//
// Panels registrieren sich über TrinityPanels.register(id, def):
//   def.title / def.subtitle   Kopfzeile
//   def.messages               WS-Typen, die das Panel verarbeitet — auch wenn
//                              es geschlossen ist (z.B. Lernfortschritt)
//   def.open(ctx)              baut den Inhalt (ctx.body) und fragt Daten an
//   def.onMessage(data, ctx)   aktualisiert Zustand/Anzeige
//   def.close(ctx)             optional (Timer aufräumen)
// Alle WebSocket-Nachrichten im Format { type: "feature_name", ... } (Auftrag).
//
// Disziplin wie im Rest des Renderers: Inhalte nur per createElement/
// textContent, nie innerHTML (siehe electron/test/panels.test.js).
(() => {
  const registry = new Map();

  // Kleiner DOM-Baukasten: h("div", {class, text, title, attrs, on}, [kinder])
  function h(tag, props, children) {
    const el = document.createElement(tag);
    const p = props || {};
    if (p.class) el.className = p.class;
    if (p.text !== undefined && p.text !== null) el.textContent = String(p.text);
    if (p.title) el.title = p.title;
    if (p.type) el.type = p.type;
    if (p.value !== undefined) el.value = p.value;
    if (p.attrs) for (const [k, v] of Object.entries(p.attrs)) if (v !== undefined && v !== null) el.setAttribute(k, String(v));
    if (p.on) for (const [evt, fn] of Object.entries(p.on)) el.addEventListener(evt, fn);
    for (const child of [].concat(children || [])) {
      if (child === null || child === undefined || child === false) continue;
      el.appendChild(typeof child === "string" ? document.createTextNode(child) : child);
    }
    return el;
  }

  // Phosphor-Icon (icons.js, Zieldatei 55.7) oder null, wenn icons.js fehlt — h() überspringt null
  function icon(name, opts) {
    return window.TrinityIcons?.svg(document, name, opts) || null;
  }

  function clear(el) {
    while (el && el.firstChild) el.removeChild(el.firstChild);
  }

  function badge(text, kind) {
    return h("span", { class: `sp-badge ${kind || ""}`, text });
  }

  function section(title, children, extra) {
    return h("div", { class: "sp-section" }, [h("div", { class: "sp-h" }, [h("span", { text: title }), extra || null]), ...[].concat(children || [])]);
  }

  function status(el, text, kind) {
    if (!el) return;
    el.textContent = text || "";
    el.className = `sp-status ${kind || ""}`;
  }

  function switchInput(checked, onChange, label) {
    const input = h("input", { type: "checkbox", attrs: { "aria-label": label || "" } });
    input.checked = !!checked;
    input.addEventListener("change", () => onChange(input.checked, input));
    return { el: h("label", { class: "sp-switch" }, [input, h("span")]), input };
  }

  function formatDate(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return String(iso);
    return d.toLocaleDateString("de-DE") + " " + d.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
  }

  function comingSoon(def) {
    return {
      title: def.title,
      subtitle: "Kommt bald",
      messages: [],
      open(ctx) {
        ctx.body.appendChild(
          section("In Arbeit", [
            h("div", { class: "sp-soon" }, [
              h("div", { class: "sp-soon-icon" }, [icon(def.icon || "wrench", { size: 22 })]),
              h("div", { text: def.description }),
              h("ul", { class: "sp-list" }, (def.bullets || []).map((b) => h("li", { text: `• ${b}` }))),
              def.hint ? h("div", { class: "sp-muted", text: def.hint }) : null,
            ]),
          ])
        );
      },
    };
  }

  // ------------------------------------------------------------------
  function create(options) {
    const send = options.send;
    const api = options.api || null;
    const panelEl = document.getElementById("side-panel");
    const titleEl = document.getElementById("side-panel-title");
    const subtitleEl = document.getElementById("side-panel-subtitle");
    const tabsEl = document.getElementById("side-panel-tabs");
    const bodyEl = document.getElementById("side-panel-body");
    const closeBtn = document.getElementById("side-panel-close");
    // Zieldatei 27.7: „?“ im Panel-Kopf blendet den Hilfetext (panel-help.js) ein und aus
    const helpBtn = document.getElementById("side-panel-help");
    let helpText = "";
    const buttons = [...document.querySelectorAll(".rail [data-panel]")];
    let openId = null;
    let hideTimer = null;
    const lastTabByGroup = new Map();
    // Anhang E.8: Fokus zurück an den Auslöser; Hinweis, wenn das Backend fehlt oder nicht antwortet
    const ANSWER_TIMEOUT_MS = 10000;
    let returnFocus = null;
    let answerTimer = null;
    let noticeEl = null;
    let opening = false;
    let requested = false;

    const ctx = {
      body: bodyEl,
      // merkt sich, ob das Panel beim Öffnen Daten angefragt hat (nur dann wird auf eine Antwort gewartet)
      send: (obj) => {
        if (opening) requested = true;
        return send(obj);
      },
      api,
      h,
      clear,
      badge,
      section,
      status,
      switchInput,
      formatDate,
      isOpen: (id) => openId === id,
      close: () => closePanel(),
      openPanel: (id) => openPanel(id, { focus: true }),
      appendToTranscript: options.appendToTranscript || (() => {}),
      isConnected: options.isConnected || (() => true),
      setTitle(title, subtitle) {
        titleEl.textContent = title || "";
        subtitleEl.textContent = subtitle || "";
      },
    };

    function setActive(id) {
      const grp = window.TrinityNavV2?.groupForPanel?.(id);
      for (const btn of buttons) {
        const active = btn.dataset.panel === id || Boolean(grp && btn.dataset.panel === grp.key);
        btn.classList.toggle("active", active);
        btn.setAttribute("aria-pressed", active ? "true" : "false");
      }
    }

    function renderTabs(id) {
      if (!tabsEl) return;
      clear(tabsEl);
      const grp = window.TrinityNavV2?.groupForPanel?.(id);
      if (!grp || grp.tabs.length <= 1) {
        tabsEl.hidden = true;
        return;
      }
      tabsEl.hidden = false;
      const tabButtons = [];
      for (const tab of grp.tabs) {
        const selected = tab.id === id;
        const btn = h("button", {
          class: "sp-tab",
          type: "button",
          text: tab.label,
          attrs: { role: "tab", "aria-selected": String(selected), tabindex: selected ? "0" : "-1" },
          on: {
            click: () => {
              if (tab.id !== openId) openPanel(tab.id, { focus: false });
            },
            keydown: (e) => {
              const at = tabButtons.indexOf(btn);
              const nextIdx = { ArrowRight: at + 1, ArrowLeft: at - 1, Home: 0, End: tabButtons.length - 1 }[e.key];
              if (nextIdx === undefined) return;
              e.preventDefault();
              const target = tabButtons[(nextIdx + tabButtons.length) % tabButtons.length];
              target?.focus();
              target?.click();
            },
          },
        });
        tabButtons.push(btn);
        tabsEl.appendChild(btn);
      }
    }

    function showNotice(text) {
      noticeEl?.remove();
      noticeEl = h("div", { class: "sp-status warn", text, attrs: { role: "status" } });
      bodyEl.prepend(noticeEl);
    }

    function answered() {
      clearTimeout(answerTimer);
      noticeEl?.remove();
      noticeEl = null;
    }

    // Die Hilfe liegt zwischen Kopf und Inhalt, damit ein Neuaufbau des Inhalts sie nicht wegwirft
    function setHelp(open) {
      panelEl.querySelector(".sp-help-box")?.remove();
      if (!helpBtn) return;
      helpBtn.setAttribute("aria-expanded", open && helpText ? "true" : "false");
      if (open && helpText) panelEl.insertBefore(h("div", { class: "sp-help-box", text: helpText, attrs: { role: "note" } }), bodyEl);
    }

    function closePanel() {
      if (!openId) return;
      setHelp(false);
      const def = registry.get(openId);
      try {
        def?.close?.(ctx);
      } catch (err) {
        console.error("Panel-Schließen fehlgeschlagen:", err);
      }
      openId = null;
      answered();
      setActive(null);
      panelEl.classList.remove("open");
      // Fokus zurück an den Knopf, der das Panel geöffnet hat — nur wenn er im Panel lag (sonst nicht wegnehmen)
      const back = returnFocus;
      returnFocus = null;
      const active = document.activeElement;
      const inPanel = !active || active === document.body || panelEl.contains(active);
      if (inPanel && back && back.isConnected && !back.hidden) back.focus();
      clearTimeout(hideTimer);
      hideTimer = setTimeout(() => {
        if (!openId) {
          panelEl.hidden = true;
          clear(bodyEl);
        }
      }, 230);
    }

    function openPanel(id, opts = {}) {
      const def = registry.get(id);
      if (!def) return;
      if (opts.focus && !panelEl.contains(document.activeElement)) returnFocus = document.activeElement;
      if (openId && openId !== id) {
        try {
          registry.get(openId)?.close?.(ctx);
        } catch (err) {
          console.error(err);
        }
      }
      clearTimeout(hideTimer);
      openId = id;
      const grp = window.TrinityNavV2?.groupForPanel?.(id);
      if (grp) lastTabByGroup.set(grp.id, id);
      setActive(id);
      renderTabs(id);
      ctx.setTitle(def.title, def.subtitle);
      clear(bodyEl);
      helpText = window.TrinityPanelHelp?.text(id) || "";
      if (helpBtn) helpBtn.hidden = !helpText;
      setHelp(false);
      panelEl.hidden = false;
      // Reflow erzwingen, damit die Einblend-Transition auch beim ersten Öffnen läuft
      void panelEl.offsetWidth;
      panelEl.classList.add("open");
      answered();
      opening = true;
      requested = false;
      try {
        def.open(ctx);
      } catch (err) {
        console.error(`Panel "${id}" konnte nicht geöffnet werden:`, err);
        bodyEl.appendChild(h("div", { class: "sp-status err", text: "Dieses Panel konnte nicht geladen werden." }));
      } finally {
        opening = false;
      }
      // Panels mit Backend-Daten bleiben ohne Verbindung oder ohne Antwort nicht stumm leer
      if (def.messages?.length) {
        if (!ctx.isConnected()) {
          showNotice("Keine Verbindung zum Backend. Die Daten erscheinen, sobald Trinity wieder verbunden ist.");
        } else if (requested) {
          answerTimer = setTimeout(() => {
            if (openId === id) showNotice("Keine Antwort vom Backend. Panel später erneut öffnen.");
          }, ANSWER_TIMEOUT_MS);
        }
      }
      if (opts.focus) panelEl.focus({ preventScroll: true });
    }

    for (const btn of buttons) {
      btn.addEventListener("click", () => {
        const id = btn.dataset.panel;
        const openGrp = window.TrinityNavV2?.groupForPanel?.(openId);
        const btnGrp = window.TrinityNavV2?.groupForPanel?.(id);
        if (openId === id || (openGrp && btnGrp && openGrp.id === btnGrp.id)) {
          closePanel();
        } else {
          const targetId = (btnGrp && lastTabByGroup.get(btnGrp.id)) || id;
          openPanel(targetId, { focus: true });
        }
      });
    }
    // Anhang E.8: Pfeiltasten in der Rail, Tab bleibt im offenen Panel (Escape schließt es)
    window.TrinityKeyboard?.bindRail(document.querySelector(".rail"));
    window.TrinityKeyboard?.bindTrap(panelEl);
    closeBtn?.addEventListener("click", closePanel);
    helpBtn?.addEventListener("click", () => setHelp(helpBtn.getAttribute("aria-expanded") !== "true"));
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && openId) closePanel();
    });

    function deliver(data) {
      let handled = false;
      for (const [pid, def] of registry) {
        if (!def.messages || !def.messages.includes(data.type)) continue;
        handled = true;
        if (pid === openId) answered();
        try {
          def.onMessage?.(data, ctx);
        } catch (err) {
          console.error(`Panel-Nachricht ${data.type} fehlgeschlagen:`, err);
        }
      }
      return handled;
    }

    // Marketplace 3b (ADR 0006 Punkt 3): das Backend stellt die Bestätigung aus. Stufe A fragt hier, Stufe B fragt
    // Electron Main mit eigenem Dialog und Gegenzeichnung. Ein Abbruch geht als confirm_cancelled an die Panels.
    async function answerOffer(offer) {
      const request = offer.request && typeof offer.request === "object" ? offer.request : {};
      let reply = null;
      try {
        if (offer.tier === "B") {
          const signed = await api?.confirmCritical?.({ nonce: offer.nonce, text: offer.text, mac_b: offer.mac_b });
          if (signed && typeof signed.sig === "string") reply = { ...request, nonce: offer.nonce, sig: signed.sig };
        } else if (window.confirm(String(offer.text || ""))) {
          reply = { ...request, nonce: offer.nonce };
        }
      } catch (err) {
        console.error("Bestätigung fehlgeschlagen:", err);
      }
      if (reply) send(reply);
      else deliver({ type: "confirm_cancelled", action: offer.action, request });
    }

    return {
      openPanel,
      closePanel,
      isOpen: (id) => openId === id,
      // Jede WS-Nachricht läuft hier durch; ein Panel reagiert nur auf seine Typen.
      handleMessage(data) {
        if (data.type === "confirm_offer") {
          answerOffer(data);
          return true;
        }
        return deliver(data);
      },
      // Nach (Wieder-)Verbinden: das offene Panel holt frische Daten.
      onConnected() {
        for (const [, def] of registry) {
          try {
            def.onConnected?.(ctx);
          } catch (err) {
            console.error(err);
          }
        }
        if (openId) openPanel(openId);
      },
    };
  }

  // ==================================================================
  // Identity — identity.md + Fakten aus dem Obsidian-Vault
  // ==================================================================
  function registerCorePanels() {
    let identityRefs = null;
    register("identity", {
      title: "Identity",
      subtitle: "Wer Trinity ist: identity.md und gemerkte Fakten aus dem Vault",
      messages: ["identity_info"],
      open(ctx) {
        const vaultLine = h("div", { class: "sp-mono", text: "…" });
        const vaultBadge = badge("prüfe", "");
        const identity = h("div", { class: "sp-pre", text: "Lade identity.md …" });
        const facts = h("ul", { class: "sp-list" });
        const factsTitle = h("span", { text: "Fakten" });
        identityRefs = { vaultLine, vaultBadge, identity, facts, factsTitle };
        ctx.body.append(
          section("Vault", [
            h("div", { class: "sp-row between" }, [vaultLine, vaultBadge]),
            h("div", { class: "sp-row" }, [
              h("button", { class: "sp-btn", type: "button", text: "Vault-Ordner öffnen", on: { click: () => ctx.send({ type: "open_vault_folder" }) } }),
              h("button", { class: "sp-btn", type: "button", text: "Aktualisieren", on: { click: () => ctx.send({ type: "identity_get" }) } }),
            ]),
          ]),
          section("identity.md", [identity]),
          h("div", { class: "sp-section" }, [h("div", { class: "sp-h" }, [factsTitle]), facts])
        );
        ctx.send({ type: "identity_get" });
      },
      onMessage(data, ctx) {
        if (!ctx.isOpen("identity") || !identityRefs) return;
        const r = identityRefs;
        r.vaultLine.textContent = data.vault_path || "kein Vault konfiguriert (memory.vault_path)";
        r.vaultBadge.textContent = data.vault_ok ? "verbunden" : "nicht gefunden";
        r.vaultBadge.className = `sp-badge ${data.vault_ok ? "on" : "err"}`;
        r.identity.textContent = data.identity || "identity.md ist leer oder fehlt.";
        r.factsTitle.textContent = `Fakten (${data.facts_count || 0}) — ${data.facts_file || ""}`;
        clear(r.facts);
        const facts = Array.isArray(data.facts) ? data.facts : [];
        if (!facts.length) r.facts.appendChild(h("li", { class: "sp-empty", text: "Noch keine Fakten gemerkt." }));
        for (const fact of facts.slice().reverse()) r.facts.appendChild(h("li", { text: `• ${fact}` }));
      },
    });

    // ================================================================
    // Settings — whitelisted Schalter aus settings.json (WS settings_*)
    // ================================================================
    // lesbare Namen der Auswahlwerte (Anhang D.6: Voreinstellungen, Schriftgröße, Kontrast)
    const OPTION_LABELS = {
      titanium: "Titanium Copper (Standard)", graphit: "Graphit Salbei", nacht: "Mitternacht Indigo", glut: "Glut",
      normal: "Normal", large: "Groß", high: "Hoch",
      particles: "Partikel (Standard)", lines: "Linien", off: "Aus",
      langsam: "Langsam", schnell: "Schnell", tief: "Tief", hoch: "Hoch",
      schmal: "Schmal", breit: "Breit", kompakt: "Kompakt", geist: "Design-Schrift (Inter, Standard)", system: "Windows-Schrift",
      stable: "Stabil (Standard)", beta: "Beta (Vorabversionen)",
      compact_7b: "Kompakt (7B, sparsamer RAM)", standard_14b: "Standard (14B, höhere Qualität)", custom: "Eigene Modellwahl",
    };
    const SETTING_LABELS = {
      "update.url": ["Update-Adresse", "HTTPS-Adresse der latest.json für Updates der Setup-Installation (leer: Updates von Hand)."],
      "update.channel": ["Update-Kanal", "Stabil oder Beta. Beta liest die latest-beta.json neben der latest.json."],
      "update.auto_check": ["Täglich nach Updates suchen", "Prüft beim Start und einmal am Tag die Update-Adresse und meldet eine neue Version. Installiert wird nur nach deiner Bestätigung."],
      "update.backup_before": ["Backup vor dem Update", "Legt vor jedem Update ein geprüftes Backup an. Schlägt es fehl, wird nichts installiert."],
      "voice_loop.enabled": ["Dauer-Gesprächsmodus", "Trinity hört dauerhaft zu (Voice Loop)."],
      "wake_word.enabled": ["Wake-Word „Hey Jarvis“", "Gesprochener Einstieg zusätzlich zu Win+J."],
      "proactive.enabled": ["Proaktive Meldungen", "Trinity meldet sich von selbst (Budget, Vorschläge, …)."],
      "response.two_stage_enabled": ["Zweistufige Antworten", "Erst ein Satz sofort, dann die volle Antwort."],
      "llm.streaming_enabled": ["Token-Streaming", "Antworten erscheinen Wort für Wort."],
      "tts.engine": ["Stimme Deutsch (TTS)", "pyttsx3 = Windows-Stimme, schnell · XTTS = natürlicher, auf CPU langsam, Lizenz nur nicht kommerziell (CPML). Englisch spricht kokoro."],
      "tts.rate": ["Sprechtempo", "Langsam, normal oder schnell — für beide Stimmen."],
      "tts.pitch": ["Tonhöhe", "Tief, normal oder hoch — nur die Windows-Stimme."],
      "tts.output_device": ["Ausgabegerät der Stimme", "Wo Trinity spricht. Windows-Standard folgt dem Standardgerät von Windows; kurze Hinweise der Windows-Stimme kommen immer dort."],
      "layout.right_column": ["Rechte Spalte", "Zeigt System, Activity, Memory und Models rechts."],
      "layout.right_width": ["Breite rechte Spalte", "Schmal, normal oder breit."],
      "layout.density": ["Dichte", "Kompakt rückt Zeilen und Abstände enger zusammen."],
      "layout.font": ["Schrift", "Design-Schrift (Inter, Zahlen in Geist Mono) oder die Windows-Schrift."],
      "layout.show_relevant": ["Abschnitt „Relevant now“", "Rechts ein- oder ausblenden."],
      "layout.show_activity": ["Abschnitt „Activity“", "Rechts ein- oder ausblenden."],
      "layout.show_memory": ["Abschnitt „Memory“", "Rechts ein- oder ausblenden."],
      "layout.show_models": ["Abschnitt „Models“", "Rechts ein- oder ausblenden."],
      "vision.enabled": ["Bild-Analyse", "Bildschirm und Bilder auswerten — lokal (LLaVA), sonst bereinigt über Gemini."],
      "image_gen.enabled": ["Bild-Generierung", "Lokale Bilderzeugung."],
      "web_research.enabled": ["Web-Recherche", "Wikipedia und DuckDuckGo, sonst ein Headless-Browser."],
      "learn.enabled": ["Lernmodus", "Skills mit Zeitvorgabe lernen (Skills-Panel)."],
      "trinity_connect.enabled": ["Trinity Connect", "Geräte-Schnittstelle auf Port 8766."],
      "ui.show_model_label": ["Modell unter Antworten", "z.B. „qwen2.5:7b · lokal“."],
      "ui.show_token_count": ["Token-Zahl unter Antworten", "Länge der Antwort in Tokens."],
      "local_llm.model_profile": ["Lokales Modell-Profil (RAM)", "Kompakt (7B) für weniger RAM, Standard (14B) für volle Qualität."],
      "memory_guard.auto_fallback": ["Automatischer RAM-Fallback", "Weicht bei knappem Arbeitsspeicher automatisch mit Hinweis auf das kleinere 7B-Modell aus."],
      "budget.daily_limit_usd": ["Tagesbudget (USD)", "Maximale Cloud-Ausgaben pro Tag in US-Dollar (0 = keine Cloud-Eskalation)."],
      "apps.search_url": ["Suchmaschine (URL)", "HTTPS-Adresse mit {query}, z. B. https://duckduckgo.com/?q={query} (leer = Standard)."],
      "deep_local.enabled": ["Deep Local (SSD-Offloading)", "Experimentelles Laden größerer Modelle mit SSD-Auslagerung."],
      "colibri.enabled": ["Colibri-Unterstützung", "Aktiviert das Colibri-Modell für schnelle lokale Hilfsaufgaben."],
      "fugu.ensemble.number_check": ["Zahlen-Check (Fugu Ensemble)", "Prüft Zahlenwerte in Antworten zusätzlich gegen Verfälschung."],
      "attachments.max_file_mb": ["Anhang-Limit je Datei (MB)", "Maximale Größe einer einzelnen Datei im Chat."],
      "attachments.max_total_mb": ["Anhang-Limit gesamt (MB)", "Maximale Gesamtgröße aller Anhänge einer Nachricht."],
      "code_agent.enabled": ["Code-Agent", "Ermöglicht mehrstufige Code-Aufgaben über den lokalen Code-Agenten."],
      "tour.enabled": ["Kurztour beim Start", "Zeigt beim ersten Start die interaktive Einführung."],
      "learn.contact": ["Wikimedia-Kontakt (optional)", "E-Mail oder URL für den Wikipedia-User-Agent gegen API-Drosselung."],
      "memory_explorer.enabled": ["Memory Explorer", "Zeigt gespeicherte Notizen und Fakten direkt im Memory-Panel."],
      "agents.run_log_enabled": ["Agenten-Laufprotokoll", "Speichert die letzten 20 Läufe eigener Agenten ohne Ergebnistext."],
      "logs.retention_days": ["Log-Aufbewahrung (Tage)", "Wie lange normale Logs behalten werden (0 = unbegrenzt)."],
      // 2026-10-28 (Fähigkeiten-Test): diese fünf standen nur mit ihrem Schlüssel da
      "ui.feedback_buttons": ["Daumen unter Antworten", "Daumen hoch/runter bewerten Antworten — daraus lernt das Routing."],
      "ui.navigation_v2": ["Navigation nach Bereichen", "Linke Leiste mit acht Hauptbereichen. Aus: die bisherige Leiste mit Gruppen. Das HUD lädt dafür neu."],
      "ui.answer_provenance": ["Grundlage unter Antworten (Prototyp)", "Knopf „Grundlage“: welche Fakten, Gespräche und Anhänge im Kontext standen. Nur mit Navigation nach Bereichen."],
      "ui.action_preview": ["Vorschau vor Aktionen (Prototyp)", "Ein Workflow startet erst nach der Vorschau: Schritte, Dateien, Dienste, Kosten, was sich nicht zurücknehmen lässt."],
      "jev.enabled": ["Jev (lokale Entscheidungen)", "Das lokale Modell prüft Befehle und was zu Groq darf."],
      "goal_engine.enabled": ["Ziele", "Langzeit-Ziele mit Teilzielen und Vorschlägen."],
      "fugu.ensemble.enabled": ["Gründlich nachdenken", "„Denk gründlich nach“: mehrere Modelle planen, antworten, prüfen."],
      "fugu.background_eval.enabled": ["Modellvergleich im Hintergrund", "Vergleicht Modelle in Ruhepausen und lernt daraus das Routing."],
      "extensions.enabled": ["Erweiterungen", "Aussehen, Verhalten und Skills aus extensions/ (Panel „Add-ons“)."],
      "weather.location": ["Wohnort fürs Wetter", "Für „Wie wird das Wetter?“ und das Briefing. Leer = Trinity fragt nach."],
      "apps.browser": ["Browser", "Für „Öffne den Browser“. Automatisch = Chrome, sonst Brave, sonst Edge."],
      // 2026-11-09 (Anhang D.6): Aussehen, wirkt sofort in HUD, Display und Shell
      "appearance.preset": ["Aussehen", "Voreinstellung der Farben."],
      "appearance.accent": ["Akzentfarbe", "Eigene Farbe als #RRGGBB, leer = Farbe der Voreinstellung."],
      "appearance.font_scale": ["Schriftgröße", "Normal oder groß (in allen Fenstern)."],
      "appearance.contrast": ["Kontrast", "Hoch macht Zweittexte und Linien heller."],
      "appearance.core_style": ["Core", "Partikel-Netz (Standard), Linien oder aus. Die Bewegung folgt weiter den Zuständen."],
    };
    let settingsRefs = null;
    // Zieldatei 6.4 (2026-11-10): Entwicklermodus — Warnung, fester Satz, Zeitraum; an/aus entscheidet das Backend
    const DEV_DURATIONS = { 30: "30 Minuten", 60: "1 Stunde", 120: "2 Stunden", 240: "4 Stunden" };
    function renderDevMode(box, info, ctx) {
      clear(box);
      if (info.active) {
        const until = new Date(info.until);
        box.append(
          h("div", { class: "sp-row between" }, [
            h("div", { class: "sp-grow" }, [
              h("div", { text: `An — bis ${until.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" })} Uhr` }),
              h("div", { class: "sp-muted sp-small", text: "Trinity darf bei einer Fehlerbehebung den Kern ändern, jede Änderung nur mit deiner Genehmigung." }),
            ]),
            h("button", { class: "sp-btn danger", type: "button", text: "Ausschalten",
              on: { click: () => ctx.send({ type: "dev_mode_disable" }) } }),
          ])
        );
        return;
      }
      const minutes = h("select", { class: "sp-select", attrs: { "aria-label": "Zeitraum" } },
        (info.durations || []).map((m) => h("option", { value: String(m), text: DEV_DURATIONS[m] || `${m} Minuten` })));
      minutes.value = String(info.default_minutes || 60);
      const sentence = h("input", { class: "sp-input sp-grow", type: "text",
        attrs: { "aria-label": "Satz zum Einschalten", placeholder: "Satz eintippen", maxlength: "80", autocomplete: "off" } });
      const enable = h("button", { class: "sp-btn danger", type: "button", text: "Einschalten",
        on: { click: () => ctx.send({ type: "dev_mode_enable", sentence: sentence.value, minutes: Number(minutes.value) }) } });
      box.append(
        h("div", { class: "sp-muted sp-small", text: info.warning || "" }),
        h("div", { class: "sp-small", text: `Zum Einschalten genau diesen Satz eintippen: „${info.sentence || ""}“` }),
        h("div", { class: "sp-row" }, [sentence, minutes, enable])
      );
    }
    // 2026-11-11: Dateizugriff — welche Ordner Trinity lesen/ändern darf und ob Cloud-Modelle Inhalte sehen (file_access.py)
    function renderFileAccess(box, folders, ctx) {
      clear(box);
      if (!folders.length) box.append(h("div", { class: "sp-empty", text: "Noch kein Ordner freigegeben." }));
      for (const folder of folders) {
        const save = (patch) => ctx.send({ type: "file_access_add", path: folder.path, write: folder.write, cloud: folder.cloud, ...patch });
        const write = switchInput(folder.write, (on) => save({ write: on }), `Ändern in ${folder.path}`);
        const cloud = switchInput(folder.cloud, (on) => save({ cloud: on }), `Cloud für ${folder.path}`);
        box.append(h("div", { class: "sp-row between" }, [
          h("div", { class: "sp-grow" }, [h("div", { text: folder.path }),
            h("div", { class: "sp-muted sp-small", text: "Lesen immer · Ändern nur mit Rückfrage · Cloud: Inhalte dürfen zu Cloud-Modellen (durch die Datenschleuse)" })]),
          h("label", { class: "sp-small", text: "Ändern" }), write.el,
          h("label", { class: "sp-small", text: "Cloud" }), cloud.el,
          h("button", { class: "sp-btn", type: "button", text: "Entziehen",
            on: { click: () => ctx.send({ type: "file_access_remove", path: folder.path }) } }),
        ]));
      }
      const input = h("input", { class: "sp-input sp-grow", type: "text",
        attrs: { "aria-label": "Ordner freigeben", placeholder: "C:\\Projekte\\mein-projekt", maxlength: "260", autocomplete: "off" } });
      box.append(h("div", { class: "sp-row" }, [input, h("button", { class: "sp-btn", type: "button", text: "Freigeben (nur lesen)",
        on: { click: () => input.value.trim() && ctx.send({ type: "file_access_add", path: input.value.trim(), write: false, cloud: false }) } })]));
    }
    // 2026-11-11: Git bei Bedarf — die Selbstentwicklung braucht es, eine Setup-Installation hat es nicht (git_tools.py)
    function renderGit(box, info, ctx) {
      clear(box);
      if (info.available && info.repo) {
        box.append(h("div", { class: "sp-muted", text: info.bundled
          ? `Git ${info.version} ist geladen, die Selbstentwicklung kann Änderungen prüfen und zurückrollen.`
          : "Git ist vorhanden, die Selbstentwicklung kann Änderungen prüfen und zurückrollen." }));
        return;
      }
      box.append(h("div", { class: "sp-muted", text:
        `Für die Selbstentwicklung braucht Trinity Git (prüfen, zurückrollen). Es kommt von Git for Windows (ca. ${info.size_mb || 40} MB, GPLv2), Prüfsumme und Signatur werden geprüft.` }));
      box.append(h("div", { class: "sp-row" }, [h("button", { class: "sp-btn", type: "button", text: "Git laden",
        on: { click: () => {
          if (!window.confirm(`Git for Windows (ca. ${info.size_mb || 40} MB) jetzt von GitHub laden?`)) return;
          status(settingsRefs.gitStatus, "Lade Git …");
          ctx.send({ type: "git_install" });
        } } })]));
    }
    // 2026-11-11: Updates der Setup-Installation (updater.py) — laden nur nach Bestätigung, Prüfsumme Pflicht
    function renderUpdate(box, info, ctx) {
      clear(box);
      const current = (info.installed && info.installed.version) || "";
      box.append(h("div", { class: "sp-muted", text: current ? `Installiert: Trinity ${current}` : (info.error || "") }));
      // Schritt 21 (27.6): Lizenz, Kanal und das Ergebnis des letzten Updates
      if (info.license) box.append(h("div", { class: "sp-muted sp-small", text: `Lizenz: ${info.license}` }));
      if (current && info.channel) box.append(h("div", { class: "sp-muted sp-small", text: `Kanal: ${OPTION_LABELS[info.channel] || info.channel}` }));
      if (info.last_update) box.append(h("div", { class: info.last_update.ok ? "sp-small" : "sp-status err", text: info.last_update.message }));
      if (current && info.error) box.append(h("div", { class: "sp-muted sp-small", text: info.error }));
      // Marketplace 3b: die Rückfrage mit den Warnungen (eigene Kern-Änderungen, Inkompatibles) baut das Backend und
      // zeigt Electron Main (Stufe B, confirm_offer)
      const compatLine = (compat, list) => {
        if (!compat) return h("div", { class: "sp-muted sp-small", text: "Kompatibilität mit deinen Erweiterungen und Agenten nicht geprüft." });
        if (Array.isArray(list) && list.length) return h("div", { class: "sp-status err", text: `Läuft mit dieser Version nicht mehr: ${list.join("; ")}` });
        return h("div", { class: "sp-muted sp-small", text: "Deine Erweiterungen und Agenten laufen auch mit dieser Version." });
      };
      if (info.available && info.latest) {
        box.append(h("div", { text: `Neu: Trinity ${info.latest.version} (${(info.latest.size / 1e9).toFixed(2)} GB)` }));
        const notes = Array.isArray(info.notes) ? info.notes : [];
        if (notes.length) {
          box.append(h("div", { class: "sp-small", text: "Was ist neu:" }));
          box.append(h("ul", { class: "sp-small" }, notes.map((note) => h("li", { text: note }))));
        }
        box.append(compatLine(info.compat, info.incompatible));
        box.append(h("div", { class: "sp-row" }, [h("button", { class: "sp-btn", type: "button", text: "Update laden und installieren",
          on: { click: () => {
            status(settingsRefs.updateStatus, "Prüfe Update …");
            ctx.send({ type: "update_install" });
          } } })]));
      } else if (current && !info.error) {
        box.append(h("div", { class: "sp-muted sp-small", text: "Trinity ist aktuell." }));
      }
      if (current && info.previous) {
        box.append(compatLine(info.previous_compat, info.previous_incompatible));
        box.append(h("div", { class: "sp-row" }, [h("button", { class: "sp-btn", type: "button", text: `Zur Vorversion zurück (${info.previous.version})`,
          on: { click: () => {
            status(settingsRefs.updateStatus, "Prüfe Vorversion …");
            ctx.send({ type: "update_install", target: "previous" });
          } } })]));
      }
      if (current) {
        box.append(h("div", { class: "sp-row" }, [h("button", { class: "sp-btn", type: "button", text: "Nach Updates suchen",
          on: { click: () => { status(settingsRefs.updateStatus, "Suche …"); ctx.send({ type: "update_check" }); } } })]));
      }
    }
    register("settings", {
      title: "Settings",
      subtitle: "Features einzeln an- und abschalten (config/settings.json)",
      messages: ["settings_info", "settings_saved", "diagnostics_result", "dev_mode_info", "dev_mode_result", "tts_test_result",
        "file_access_info", "file_access_saved", "git_info", "git_install_progress", "git_install_result",
        "update_info", "update_progress", "update_result", "confirm_cancelled"],
      onConnected(ctx) {
        ctx.send({ type: "dev_mode_get" });       // die Anzeige in der Kopfzeile gilt auch bei geschlossenem Panel
      },
      open(ctx) {
        const list = h("div", { class: "sp-list" }, [h("div", { class: "sp-empty", text: "Lade Einstellungen …" })]);
        const statusLine = h("div", { class: "sp-status" });
        // B4 (2026-09-26): Diagnose-Paket für Tester — Logs, Versionen, Einstellungen ohne Geheimnisse.
        const diagStatus = h("div", { class: "sp-status" });
        const diagOpen = h("button", {
          class: "sp-btn", type: "button", text: "Ordner öffnen",
          on: { click: () => ctx.send({ type: "diagnostics_open" }) },
        });
        diagOpen.hidden = true;
        const diagBtn = h("button", {
          class: "sp-btn", type: "button", text: "Diagnose-Paket erstellen",
          on: { click: () => { status(diagStatus, "Erstelle Diagnose-Paket …"); ctx.send({ type: "diagnostics_create" }); } },
        });
        const devBox = h("div", { class: "sp-list" }, [h("div", { class: "sp-empty", text: "Lade …" })]);
        const devStatus = h("div", { class: "sp-status" });
        const fileBox = h("div", { class: "sp-list" }, [h("div", { class: "sp-empty", text: "Lade …" })]);
        const fileStatus = h("div", { class: "sp-status" });
        const gitBox = h("div", { class: "sp-list" }, [h("div", { class: "sp-empty", text: "Lade …" })]);
        const gitStatus = h("div", { class: "sp-status" });
        const updateBox = h("div", { class: "sp-list" }, [h("div", { class: "sp-empty", text: "Lade …" })]);
        const updateStatus = h("div", { class: "sp-status" });
        settingsRefs = { list, statusLine, diagStatus, diagOpen, devBox, devStatus, fileBox, fileStatus, gitBox, gitStatus,
          updateBox, updateStatus };
        const setupBtn = h("button", {
          class: "sp-btn", type: "button", text: "Einrichtungsassistent öffnen",
          on: { click: () => ctx.api?.openSetup?.("all") },
        });
        const restartBtn = h("button", {
          class: "sp-btn danger", type: "button", text: "Backend neu starten",
          on: {
            click: async () => {
              if (!ctx.api?.restartBackend) return status(statusLine, "Neustart ist hier nicht verfügbar.", "err");
              if (!window.confirm("Backend jetzt neu starten? Laufende Antworten brechen ab.")) return;
              status(statusLine, "Starte Backend neu …");
              const result = await ctx.api.restartBackend().catch(() => null);
              status(statusLine, result && result.ok ? "Backend wird neu gestartet." : "Neustart fehlgeschlagen.", result && result.ok ? "ok" : "err");
            },
          },
        });
        ctx.body.append(
          section("Features", [list, statusLine]),
          // 2026-11-12: Sprachen und Stimmen (panel-languages.js)
          section("Sprachen", [h("div", { class: "sp-row" }, [h("button", {
            class: "sp-btn", type: "button", text: "Sprachen und Stimmen …", on: { click: () => ctx.openPanel("languages") },
          })]), h("div", { class: "sp-muted", text: "Welche Sprachen Trinity erkennt, in welchen sie antwortet, und die lokalen Stimmen dazu." })]),
          section("System", [h("div", { class: "sp-row" }, [setupBtn, restartBtn]),
            h("div", { class: "sp-muted", text: "API-Keys der Cloud-Provider stehen im Models-Panel." })]),
          // 2026-11-12 (Zieldatei 8.4): Schutzregeln für unter 18 und Elternfunktionen (panel-junior.js)
          section("Junior-Modus", [h("div", { class: "sp-row" }, [h("button", {
            class: "sp-btn", type: "button", text: "Junior-Modus …", on: { click: () => ctx.openPanel("junior") },
          })]), h("div", { class: "sp-muted", text: "Schutzregeln für Jugendliche, Eltern-PIN, Module und eine Nutzungsübersicht ohne Gesprächsinhalte." })]),
          section("Entwicklermodus", [devBox, devStatus]),
          section("Selbstentwicklung", [gitBox, gitStatus]),
          section("Updates", [updateBox, updateStatus]),
          section("Dateizugriff", [h("div", { class: "sp-muted", text: "Ordner, in denen Trinity lesen darf — zum Beispiel für das Coding im Terminal (Befehl trinity). Nicht freigegebene Ordner bleiben gesperrt." }), fileBox, fileStatus]),
          section("Hilfe bei Problemen", [
            h("div", { class: "sp-muted", text: "Eine ZIP-Datei mit Logs und Versionen zum Verschicken — ohne API-Keys, Tokens und Gesprächsverlauf." }),
            h("div", { class: "sp-row" }, [diagBtn, diagOpen]), diagStatus,
          ])
        );
        ctx.send({ type: "settings_get" });
        ctx.send({ type: "dev_mode_get" });
        ctx.send({ type: "file_access_get" });
        ctx.send({ type: "git_status" });
        ctx.send({ type: "update_check" });
      },
      onMessage(data, ctx) {
        if (data.type === "dev_mode_info") window.TrinityDevMode?.apply(document, data);
        if (!ctx.isOpen("settings") || !settingsRefs) return;
        if (data.type === "dev_mode_info") {
          renderDevMode(settingsRefs.devBox, data, ctx);
          return;
        }
        if (data.type === "dev_mode_result") {
          status(settingsRefs.devStatus, data.message || "", data.ok ? "ok" : "err");
          return;
        }
        if (data.type === "update_info") {
          renderUpdate(settingsRefs.updateBox, data, ctx);
          status(settingsRefs.updateStatus, "");
          return;
        }
        if (data.type === "update_progress") {
          status(settingsRefs.updateStatus, data.text || `Lade Update … ${data.percent} %`);
          return;
        }
        if (data.type === "update_result") {
          status(settingsRefs.updateStatus, data.message || "", data.ok ? "ok" : "err");
          return;
        }
        if (data.type === "confirm_cancelled") {        // Marketplace 3b
          if (data.action === "update_install") status(settingsRefs.updateStatus, "Abgebrochen.");
          return;
        }
        if (data.type === "git_info") {
          renderGit(settingsRefs.gitBox, data, ctx);
          return;
        }
        if (data.type === "git_install_progress") {
          status(settingsRefs.gitStatus, `Lade Git … ${data.percent} %`);
          return;
        }
        if (data.type === "git_install_result") {
          status(settingsRefs.gitStatus, data.message || "", data.ok ? "ok" : "err");
          return;
        }
        if (data.type === "file_access_info" || data.type === "file_access_saved") {
          renderFileAccess(settingsRefs.fileBox, data.folders || [], ctx);
          if (data.type === "file_access_saved") status(settingsRefs.fileStatus, data.message || "", data.ok ? "ok" : "err");
          return;
        }
        if (data.type === "diagnostics_result") {
          status(settingsRefs.diagStatus, data.message || (data.ok ? "Erstellt." : "Fehler."), data.ok ? "ok" : "err");
          settingsRefs.diagOpen.hidden = !data.ok;
          return;
        }
        if (data.type === "settings_saved") {
          status(settingsRefs.statusLine, data.message || (data.ok ? "Gespeichert." : "Fehler."), data.ok ? "ok" : "err");
          if (!data.ok) ctx.send({ type: "settings_get" });
          return;
        }
        if (data.type === "tts_test_result") {
          status(settingsRefs.statusLine, data.message || "", data.ok ? "ok" : "err");
          return;
        }
        clear(settingsRefs.list);
        for (const item of data.settings || []) {
          const [label, desc] = SETTING_LABELS[item.key] || [item.key, ""];
          let control;
          if (item.kind === "number") {
            const input = h("input", {
              class: "sp-input", type: "number", value: String(item.value ?? 0),
              attrs: { "aria-label": label, min: String(item.min ?? 0), max: String(item.max ?? 9999), step: String(item.step ?? 1) },
            });
            const saveBtn = h("button", { class: "sp-btn", type: "button", text: "Speichern",
              on: { click: () => ctx.send({ type: "settings_update", key: item.key, value: Number(input.value) }) } });
            control = h("div", { class: "sp-row" }, [input, saveBtn]);
          } else if (item.kind === "text") {
            // 2026-11-07 (Kriterium 8): Textwerte statt settings.json — das Backend prüft sie nach fester Regel
            const input = h("input", { class: "sp-input", type: "text", value: item.value || "", attrs: { "aria-label": label, maxlength: "260" } });
            const saveBtn = h("button", { class: "sp-btn", type: "button", text: "Speichern",
              on: { click: () => ctx.send({ type: "settings_update", key: item.key, value: input.value }) } });
            control = h("div", { class: "sp-row" }, [input, saveBtn]);
          } else if (Array.isArray(item.options)) {
            const empty = item.key === "tts.output_device" ? "Windows-Standard" : "automatisch";
            control = h("select", { class: "sp-select", attrs: { "aria-label": label } },
              item.options.map((opt) => h("option", { value: opt, text: OPTION_LABELS[opt] || opt || empty })));
            control.value = item.value;
            control.addEventListener("change", () => ctx.send({ type: "settings_update", key: item.key, value: control.value }));
            if (item.key === "tts.output_device") {
              // 2026-11-22 (Nutzer: „ich kann Trinity nicht hören“): Testsatz über das gewählte Gerät
              const testBtn = h("button", { class: "sp-btn", type: "button", text: "Stimme testen",
                on: { click: () => ctx.send({ type: "tts_test" }) } });
              control = h("div", { class: "sp-row" }, [control, testBtn]);
            }
          } else {
            control = switchInput(item.value, (checked) => ctx.send({ type: "settings_update", key: item.key, value: checked }), label).el;
          }
          settingsRefs.list.appendChild(
            h("div", { class: "sp-row between" }, [
              h("div", { class: "sp-grow" }, [
                h("div", { text: label }),
                h("div", { class: "sp-muted sp-small" }, [desc, item.live ? "" : " · wirkt nach Neustart"]),
              ]),
              control,
            ])
          );
        }
      },
    });

    // ================================================================
    // Memory — Vault-Übersicht + Codebase-RAG
    // ================================================================
    let memoryRefs = null;
    // 2026-11-18 (Zieldatei 27.2): Memory Explorer — Kategorien, Suche, Herkunft und Datum, Fakten korrigieren,
    // Löschen nur nach Rückfrage. Gesucht wird auf Enter oder Knopf, nicht bei jedem Tastendruck (läuft über den Vault).
    const memoryExplore = (ctx) => ctx.send({ type: "memory_explore", query: memoryRefs.query.value, category: memoryRefs.category.value });
    const memoryFlags = (flags) => (flags || []).map((f) => badge(f, "warn"));
    // Marketplace 3b: die Rückfrage (mit „Kopien können noch hier liegen“) stellt das Backend über confirm_offer
    function memoryConfirmDelete(_what, ctx, payload) {
      ctx.send({ type: "memory_change", ...payload });
    }
    // 2026-11-21 (Zieldatei 37, PROTOTYP): Lebensbereiche innerhalb von Personal — anlegen, umbenennen, abschalten,
    // zusammenlegen. Gelöscht wird nie (37.2); Namen gehen nur als Text ins DOM.
    const areaName = (id) => (id ? (memoryRefs.areas.find((a) => a.id === id) || { label: id }).label : "Allgemein");
    function memoryAreaRow(area, ctx) {
      const r = memoryRefs;
      if (area.enabled === false) {
        return h("li", { class: "sp-row between sp-small" }, [
          h("span", { class: "sp-grow sp-muted", text: `${area.label} · ${area.merged_into ? `zusammengelegt in ${areaName(area.merged_into)}` : "abgeschaltet"}` }),
          h("button", { class: "sp-btn", type: "button", text: "Wieder einschalten",
            on: { click: () => ctx.send({ type: "areas_save", items: [{ id: area.id, label: area.label, enabled: true }] }) } }),
        ]);
      }
      const label = h("input", { class: "sp-input sp-grow", type: "text", value: area.label,
        attrs: { "aria-label": `Name des Bereichs ${area.label}`, maxlength: "40", autocomplete: "off" } });
      const others = r.areas.filter((a) => a.enabled !== false && a.id !== area.id);
      const target = h("select", { class: "sp-select", attrs: { "aria-label": `${area.label} zusammenlegen mit` } },
        others.map((a) => h("option", { value: a.id, text: a.label })));
      const merge = () => {
        if (!target.value) return;
        ctx.send({ type: "area_merge", source: area.id, target: target.value });     // Rückfrage: confirm_offer
      };
      return h("li", { class: "sp-row" }, [label,
        h("button", { class: "sp-btn", type: "button", text: "Umbenennen",
          on: { click: () => ctx.send({ type: "areas_save", items: [{ id: area.id, label: label.value, enabled: true }] }) } }),
        h("button", { class: "sp-btn", type: "button", text: "Abschalten",
          on: { click: () => ctx.send({ type: "areas_save", items: [{ id: area.id, label: area.label, enabled: false }] }) } }),
        others.length ? target : null,
        others.length ? h("button", { class: "sp-btn", type: "button", text: "Zusammenlegen", on: { click: merge } }) : null,
      ]);
    }
    function renderMemoryAreas(data, ctx) {
      const r = memoryRefs;
      r.areas = Array.isArray(data.areas) ? data.areas : [];
      r.activeArea = data.area || "";
      clear(r.areaList);
      for (const a of r.areas) r.areaList.appendChild(memoryAreaRow(a, ctx));
      if (!r.areas.length) r.areaList.appendChild(h("li", { class: "sp-empty", text: "Noch keine Bereiche. Ohne Bereiche bleibt alles wie bisher." }));
      r.areaActive.textContent = data.context === "personal" ? `Aktiv: ${data.area_label || "Allgemein"}` : "Lebensbereiche gibt es nur im Kontext Personal.";
    }
    function memoryFactRow(fact, ctx) {
      const row = h("li", { class: "sp-card" });
      const related = fact.related || [];
      const edit = () => {
        clear(row);
        const input = h("input", { class: "sp-input sp-grow", type: "text", value: fact.text,
          attrs: { "aria-label": "Fakt korrigieren", maxlength: "200", autocomplete: "off" } });
        const save = () => ctx.send({ type: "memory_change", action: "edit_fact", old: fact.text, new: input.value });
        input.addEventListener("keydown", (e) => { if (e.key === "Enter") save(); if (e.key === "Escape") show(); });
        row.append(h("div", { class: "sp-row" }, [input,
          h("button", { class: "sp-btn", type: "button", text: "Speichern", on: { click: save } }),
          h("button", { class: "sp-btn", type: "button", text: "Abbrechen", on: { click: () => show() } })]));
        input.focus();
      };
      // 2026-11-21 (Zieldatei 36.4/36.5): Status, Bestätigung, Datenklasse, Gültigkeit, Verwendung, alte Fassungen
      const setMeta = (fields) => ctx.send({ type: "memory_change", action: "set_fact_meta", text: fact.text, ...fields });
      const pick = (label, options, value, field) => {
        const sel = h("select", { class: "sp-select", attrs: { "aria-label": label } }, options.map((o) => h("option", { value: o, text: o })));
        sel.value = value;
        sel.addEventListener("change", () => setMeta({ [field]: sel.value }));
        return sel;
      };
      const details = () => {
        const until = h("input", { class: "sp-input", type: "date", value: fact.valid_until || "", attrs: { "aria-label": "Gültig bis" } });
        // 37.5: Bereich wechseln; vertrauliche und geheime Fakten erst nach Rückfrage (Marketplace 3b: confirm_offer)
        const areas = [{ id: "", label: "Allgemein" }, ...memoryRefs.areas.filter((a) => a.enabled !== false || a.id === fact.area)];
        const area = h("select", { class: "sp-select", attrs: { "aria-label": "Bereich" } }, areas.map((a) => h("option", { value: a.id, text: a.label })));
        area.value = fact.area || "";
        area.addEventListener("change", () => setMeta({ area: area.value }));
        until.addEventListener("change", () => setMeta({ valid_until: until.value }));
        const use = switchInput(fact.use !== false, (on) => setMeta({ use: on }), "Automatisch in Antworten verwenden");
        const history = fact.history || [];
        return h("div", { class: "sp-list", attrs: { "data-fact-details": "" } }, [
          h("div", { class: "sp-row sp-small" }, [
            pick("Status", memoryRefs.statuses, fact.status, "status"),
            pick("Datenklasse", memoryRefs.dataClasses, fact.data_class, "data_class"),
            h("span", { text: "gültig bis" }), until,
            memoryRefs.areas.length || fact.area ? area : null,
            use.el, h("span", { text: "automatisch verwenden" }),
          ]),
          history.length ? h("ul", { class: "sp-list" }, history.map((v) => h("li", { class: "sp-row between sp-small" }, [
            h("span", { class: "sp-grow sp-muted", text: `${formatDate(v.time)}: ${v.text}` }),
            h("button", { class: "sp-btn", type: "button", text: "Zurück",
              on: { click: () => ctx.send({ type: "memory_change", action: "edit_fact", old: fact.text, new: v.text }) } }),
          ]))) : h("div", { class: "sp-small sp-muted", text: "Keine älteren Fassungen." }),
        ]);
      };
      const show = () => {
        clear(row);
        const meta = [fact.status || "EINSCHÄTZUNG", fact.confirmed ? "bestätigt" : "unbestätigt", fact.data_class || "persönlich",
          fact.valid_until ? `gültig bis ${fact.valid_until}` : "", fact.use === false ? "nicht automatisch verwendet" : "",
          fact.area ? `Bereich ${areaName(fact.area)}` : ""].filter(Boolean).join(" · ");
        const more = h("div");
        row.append(
          h("div", { class: "sp-row between" }, [
            h("span", { class: "sp-grow", text: fact.text, title: related.length ? `Ähnlich: ${related.join(" · ")}` : "" }),
            fact.confirmed ? null : h("button", { class: "sp-btn", type: "button", text: "Bestätigen",
              on: { click: () => ctx.send({ type: "memory_change", action: "confirm_fact", text: fact.text }) } }),
            h("button", { class: "sp-btn", type: "button", text: "Details", attrs: { "aria-expanded": "false" },
              on: { click: (e) => { const open = !more.firstChild; clear(more); if (open) more.append(details()); e.currentTarget.setAttribute("aria-expanded", String(open)); } } }),
            h("button", { class: "sp-btn", type: "button", text: "Bearbeiten", on: { click: edit } }),
            h("button", { class: "sp-btn danger", type: "button", text: "Löschen",
              on: { click: () => memoryConfirmDelete(`Den Fakt „${fact.text}“`, ctx, { action: "delete_fact", text: fact.text }) } }),
          ]),
          h("div", { class: "sp-row sp-small sp-muted" }, [h("span", { text: `${fact.source}${fact.time ? ` · ${formatDate(fact.time)}` : ""} · ${meta}` }), ...memoryFlags(fact.flags)]),
          more
        );
      };
      show();
      return row;
    }
    function memoryNoteRow(note, ctx) {
      return h("li", { class: "sp-card" }, [
        h("div", { class: "sp-row between" }, [
          h("span", { class: "sp-grow", text: note.title }),
          h("button", { class: "sp-btn", type: "button", text: "Lesen", on: { click: () => ctx.send({ type: "memory_note_read", path: note.path }) } }),
          note.deletable ? h("button", { class: "sp-btn danger", type: "button", text: "Löschen",
            on: { click: () => memoryConfirmDelete(`Die Notiz ${note.path}`, ctx, { action: "delete_note", path: note.path }) } }) : null,
        ]),
        h("div", { class: "sp-small sp-muted", text: `${note.path} · ${note.kind} · ${note.origin} · in Antworten: ${note.uses} · geändert ${formatDate(note.modified)}` }),
        note.preview ? h("div", { class: "sp-small", text: note.preview }) : null,
        (note.flags || []).length ? h("div", { class: "sp-row" }, memoryFlags(note.flags)) : null,
      ]);
    }
    function renderMemoryEntries(data, ctx) {
      const r = memoryRefs;
      if (!data.ok) return status(r.explorerStatus, data.error, "warn");
      r.copies = data.other_copies || [];
      r.statuses = data.statuses || ["FAKT", "EINSCHÄTZUNG", "SPEKULATION"];
      r.dataClasses = data.data_classes || ["öffentlich", "unkritisch", "persönlich", "vertraulich", "geheim"];
      clear(r.category);
      r.category.appendChild(h("option", { value: "", text: "Alle Kategorien" }));
      for (const c of data.categories || []) r.category.appendChild(h("option", { value: c.name, text: `${c.name} (${c.notes}) · ${c.kind}`, title: c.origin }));
      r.category.value = data.category || "";
      const current = (data.categories || []).find((c) => c.name === data.category);
      r.dropCategory.hidden = !(current && current.deletable);
      // PE-5 (27.2): welche Agenten diesen Bereich laut Vertrag lesen oder schreiben dürfen
      const access = (current && current.agents) || [];
      r.access.textContent = !current ? "" : access.length
        ? `Zugriff laut Vertrag: ${access.map((a) => `${a.name} (${a.mode === "write" ? "schreiben" : "lesen"}${a.status === "active" ? "" : ", nicht aktiv"})`).join(", ")}`
        : "Kein Agent hat laut Vertrag Zugriff auf diesen Bereich.";
      clear(r.facts);
      for (const f of data.facts || []) r.facts.appendChild(memoryFactRow(f, ctx));
      if (!(data.facts || []).length) r.facts.appendChild(h("li", { class: "sp-empty", text: data.query ? "Kein Fakt passt." : "Noch keine Fakten." }));
      clear(r.notes);
      for (const n of data.notes || []) r.notes.appendChild(memoryNoteRow(n, ctx));
      if (!(data.notes || []).length) r.notes.appendChild(h("li", { class: "sp-empty", text: "Keine Notiz passt." }));
      const more = (data.total || 0) - (data.notes || []).length;
      if (more > 0) r.notes.appendChild(h("li", { class: "sp-muted sp-small", text: `${more} weitere — Suche oder Kategorie eingrenzen.` }));
    }
    function renderMemoryNote(data) {
      const r = memoryRefs;
      clear(r.reader);
      if (!data.ok) return status(r.explorerStatus, data.error, "warn");
      r.reader.append(h("div", { class: "sp-card" }, [
        h("div", { class: "sp-row between" }, [h("span", { class: "sp-mono sp-grow", text: data.path }),
          h("button", { class: "sp-btn", type: "button", text: "Schließen", on: { click: () => clear(r.reader) } })]),
        h("div", { class: "sp-small sp-muted", text: `${data.kind} · ${data.origin} · in Antworten: ${data.uses} · angelegt ${formatDate(data.created)} · geändert ${formatDate(data.modified)}${data.deletable ? "" : " · nur lesen"}` }),
        h("pre", { class: "sp-pre", text: `${data.text}${data.truncated ? "\n…" : ""}` }),
      ]));
    }
    // Zieldatei 40 (2026-11-21, PROTOTYP): Wissenszentrale — Quellen mit Rechten, Einlesen, Suche mit wörtlichen Ausschnitten.
    // Ausschnitte stehen nur hier, nie im Gespräch; „Original öffnen“ schickt nur die Dokument-Nummer.
    let knowledgeRefs = null;
    const KNOWLEDGE_KINDS = [["", "alle Arten"], ["text", "Text"], ["pdf", "PDF"], ["word", "Word"], ["excel", "Excel"],
      ["powerpoint", "PowerPoint"], ["html", "Webseite"], ["image", "Bild"], ["audio", "Audio"]];
    function knowledgeSection(ctx) {
      const list = h("ul", { class: "sp-list" });
      const info = h("div", { class: "sp-small sp-muted" });
      const st = h("div", { class: "sp-status" });
      const path = h("input", { class: "sp-input sp-grow", type: "text",
        attrs: { "aria-label": "Ordner oder Datei als Quelle", placeholder: "Pfad in einem freigegebenen Ordner", maxlength: "260", autocomplete: "off" } });
      const dataClass = h("select", { class: "sp-select", attrs: { "aria-label": "Datenklasse der Quelle" } });
      const query = h("input", { class: "sp-input sp-grow", type: "search",
        attrs: { "aria-label": "In Dokumenten suchen", placeholder: "Wortlaut oder Bedeutung, dann Enter", maxlength: "200", autocomplete: "off" } });
      const name = h("input", { class: "sp-input", type: "text", attrs: { "aria-label": "Dateiname enthält", placeholder: "Dateiname", maxlength: "100", autocomplete: "off" } });
      const from = h("input", { class: "sp-input", type: "date", attrs: { "aria-label": "Geändert ab" } });
      const to = h("input", { class: "sp-input", type: "date", attrs: { "aria-label": "Geändert bis" } });
      const kind = h("select", { class: "sp-select", attrs: { "aria-label": "Art" } }, KNOWLEDGE_KINDS.map(([v, t]) => h("option", { value: v, text: t })));
      const results = h("ul", { class: "sp-list" });
      const resultStatus = h("div", { class: "sp-status" });
      const add = () => { if (path.value.trim()) ctx.send({ type: "knowledge_add", path: path.value.trim(), data_class: dataClass.value || "persönlich" }); };
      const search = () => {
        status(resultStatus, "Suche …");
        ctx.send({ type: "knowledge_search", query: query.value.trim(), name: name.value.trim(), date_from: from.value, date_to: to.value, kind: kind.value });
      };
      path.addEventListener("keydown", (e) => { if (e.key === "Enter") add(); });
      query.addEventListener("keydown", (e) => { if (e.key === "Enter") search(); });
      knowledgeRefs = { list, info, st, path, dataClass, results, resultStatus };
      return section("Wissenszentrale", [
        h("div", { class: "sp-small sp-muted", text: "Eigene Dokumente auffindbar machen. Eine Quelle liegt in einem freigegebenen Ordner (Settings → Dateizugriff) und wird nur gelesen, nie geändert. Der Suchindex liegt lokal im Vault und verlässt den PC nicht." }),
        info, list,
        h("div", { class: "sp-row" }, [path, dataClass, h("button", { class: "sp-btn", type: "button", text: "Als Quelle hinzufügen", on: { click: add } })]),
        st,
        h("div", { class: "sp-row" }, [query, h("button", { class: "sp-btn", type: "button", text: "Suchen", on: { click: search } })]),
        h("div", { class: "sp-row" }, [name, from, to, kind]),
        resultStatus, results,
      ]);
    }
    function knowledgeSourceRow(source, rights, ctx) {
      const row = h("li", { class: "sp-card" });
      const done = source.indexed_at
        ? `${source.documents} Dateien, eingelesen ${formatDate(source.indexed_at)}`
          + (source.problems ? `, ${source.problems} nur teilweise lesbar` : "")
          + (source.documents > source.semantic ? `, ${source.documents - source.semantic} ohne Suche nach Bedeutung` : "")
        : "noch nicht eingelesen";
      const rightsRow = h("div", { class: "sp-row" });
      for (const r of rights) {
        if (r.settable) {
          const sw = switchInput(!!source.rights[r.id], (on) => ctx.send({ type: "knowledge_rights", id: source.id, right: r.id, on }), `${r.label}: ${source.path}`);
          rightsRow.append(h("span", { class: "sp-small", text: r.label }), sw.el);
        } else {
          rightsRow.append(h("span", { class: "sp-small sp-muted", text: `${r.label}: nie` }));
        }
      }
      const blocked = !!source.problem || !source.rights.read;
      const scan = () => { status(knowledgeRefs.st, `Lese ${source.path} ein …`); ctx.send({ type: "knowledge_scan", id: source.id }); };
      const remove = () => {
        if (window.confirm(`„${source.path}“ als Quelle entfernen? Der Suchindex dazu wird gelöscht, die Dateien bleiben.`)) ctx.send({ type: "knowledge_remove", id: source.id });
      };
      row.append(
        h("div", { class: "sp-row between" }, [h("span", { class: "sp-mono sp-grow", text: source.path }),
          badge(source.context === "work" ? "Work" : "Personal", ""), badge(source.data_class, "")]),
        source.problem ? h("div", { class: "sp-status warn", text: `Gesperrt: ${source.problem}` }) : h("div", { class: "sp-small sp-muted", text: done }),
        rightsRow,
        h("div", { class: "sp-row" }, [
          h("button", { class: "sp-btn", type: "button", text: source.indexed_at ? "Neu einlesen" : "Einlesen", attrs: blocked ? { disabled: "" } : {}, on: { click: scan } }),
          h("button", { class: "sp-btn danger", type: "button", text: "Entfernen", on: { click: remove } }),
        ]));
      return row;
    }
    function renderKnowledge(data, ctx) {
      const r = knowledgeRefs;
      if (!r) return;
      if (!r.dataClass.options.length) {
        for (const c of data.data_classes || []) r.dataClass.appendChild(h("option", { value: c, text: c }));
        r.dataClass.value = "persönlich";
      }
      r.info.textContent = data.enabled
        ? `Gesucht wird nur in Quellen des aktiven Kontexts (${data.context === "work" ? "Work" : "Personal"}) mit Lese- und Suchrecht.`
        : "Die Wissenszentrale ist aus oder es gibt keinen Vault.";
      clear(r.list);
      for (const s of data.sources || []) r.list.appendChild(knowledgeSourceRow(s, data.rights || [], ctx));
      if (!(data.sources || []).length) r.list.appendChild(h("li", { class: "sp-empty", text: "Noch keine Quelle." }));
      if (data.type === "knowledge_saved" || data.type === "knowledge_scanned") {
        status(r.st, data.message || "", data.ok ? "" : "warn");
        if (data.ok && data.type === "knowledge_saved") r.path.value = "";
      }
    }
    function renderKnowledgeResults(data, ctx) {
      const r = knowledgeRefs;
      if (!r) return;
      clear(r.results);
      const items = data.results || [];
      status(r.resultStatus, items.length ? `${data.total || items.length} Funde. ${data.note || ""}` : (data.message || "Nichts gefunden."), items.length ? "" : "warn");
      for (const item of items) {
        const card = h("li", { class: "sp-card" }, [
          h("div", { class: "sp-row between" }, [h("span", { class: "sp-card-title sp-grow", text: item.name }), badge(item.match, ""),
            h("span", { class: "sp-small sp-muted", text: formatDate(item.modified) })]),
          h("div", { class: "sp-mono sp-small sp-muted", text: item.path }),
          item.snippet ? h("div", { class: "sp-small", text: `„${item.snippet}“` }) : null,
          (item.limits || []).length ? h("div", { class: "sp-status warn", text: item.limits.join(" · ") }) : null,
          h("div", { class: "sp-row" }, [h("button", { class: "sp-btn", type: "button", text: "Original öffnen", on: { click: () => ctx.send({ type: "knowledge_open", id: item.id }) } })]),
        ]);
        r.results.appendChild(card);
      }
    }

    register("memory", {
      title: "Memory",
      subtitle: "Obsidian-Vault, Sitzung und Codebase-Wissen",
      messages: ["memory_info", "memory_entries", "memory_note", "memory_result", "context_info", "area_error", "confirm_cancelled",
        "knowledge_info", "knowledge_saved", "knowledge_scanned", "knowledge_results", "knowledge_opened"],
      open(ctx) {
        const vault = h("div", { class: "sp-mono", text: "…" });
        const vaultBadge = badge("prüfe", "");
        const folders = h("ul", { class: "sp-list" });
        const recent = h("ul", { class: "sp-list" });
        const stats = h("div", { class: "sp-list" });
        const query = h("input", { class: "sp-input sp-grow", type: "search",
          attrs: { "aria-label": "Erinnerungen durchsuchen", placeholder: "Suchbegriff, dann Enter", maxlength: "100", autocomplete: "off" } });
        const category = h("select", { class: "sp-select", attrs: { "aria-label": "Kategorie" } }, [h("option", { value: "", text: "Alle Kategorien" })]);
        const dropCategory = h("button", { class: "sp-btn danger", type: "button", text: "Kategorie löschen", attrs: { hidden: "" } });
        const explorerStatus = h("div", { class: "sp-status" });
        const access = h("div", { class: "sp-small sp-muted", attrs: { "data-memory-access": "" } });
        const facts = h("ul", { class: "sp-list" });
        const notes = h("ul", { class: "sp-list" });
        const reader = h("div");
        const areaList = h("ul", { class: "sp-list" });
        const areaActive = h("div", { class: "sp-small sp-muted" });
        const areaStatus = h("div", { class: "sp-status" });
        const areaNew = h("input", { class: "sp-input sp-grow", type: "text",
          attrs: { "aria-label": "Neuer Lebensbereich", placeholder: "z. B. Familie, Gesundheit, Finanzen", maxlength: "40", autocomplete: "off" } });
        const addArea = () => { if (areaNew.value.trim()) ctx.send({ type: "areas_save", items: [{ label: areaNew.value }] }); };
        areaNew.addEventListener("keydown", (e) => { if (e.key === "Enter") addArea(); });
        memoryRefs = { vault, vaultBadge, folders, recent, stats, query, category, dropCategory, explorerStatus, access, facts, notes, reader, copies: [],
          areaList, areaActive, areaStatus, areaNew, areas: [], activeArea: "" };
        query.addEventListener("keydown", (e) => { if (e.key === "Enter") memoryExplore(ctx); });
        category.addEventListener("change", () => memoryExplore(ctx));
        dropCategory.addEventListener("click", () => memoryConfirmDelete(`Alle Notizen in „${category.value}“`, ctx, { action: "delete_category", category: category.value }));
        ctx.body.append(
          section("Vault", [
            h("div", { class: "sp-row between" }, [vault, vaultBadge]),
            h("div", { class: "sp-row" }, [
              h("button", { class: "sp-btn", type: "button", text: "Im Explorer öffnen", on: { click: () => ctx.send({ type: "open_vault_folder" }) } }),
              h("button", { class: "sp-btn", type: "button", text: "Aktualisieren", on: { click: () => ctx.send({ type: "memory_get" }) } }),
            ]),
          ]),
          section("Wissen", [stats]),
          section("Erinnerungen durchsuchen", [
            h("div", { class: "sp-row" }, [query, category,
              h("button", { class: "sp-btn", type: "button", text: "Suchen", on: { click: () => memoryExplore(ctx) } }), dropCategory]),
            explorerStatus,
            access,
            reader,
          ]),
          section("Fakten", [h("div", { class: "sp-small sp-muted", text: "Fließen in jede Antwort ein. identity.md und laufende Sitzungen lassen sich hier nur lesen." }), facts]),
          section("Notizen", [notes]),
          section("Lebensbereiche", [
            h("div", { class: "sp-small sp-muted", text: "Nur in Personal. Jeder Bereich hat eine eigene Sitzung, eigene Fakten und einen eigenen Rückblick. Allgemeine Fakten gelten überall. Ein Bereich gibt keine Rechte und schickt nichts nach außen. Gewählt wird oben neben Personal | Work." }),
            areaActive, areaList,
            h("div", { class: "sp-row" }, [areaNew, h("button", { class: "sp-btn", type: "button", text: "Hinzufügen", on: { click: addArea } })]),
            areaStatus,
          ]),
          knowledgeSection(ctx),
          section("Ordner", [folders]),
          section("Zuletzt geändert", [recent])
        );
        ctx.send({ type: "memory_get" });
        ctx.send({ type: "context_get" });   // Bereiche kommen mit context_info
        ctx.send({ type: "knowledge_get" });
        memoryExplore(ctx);
      },
      onMessage(data, ctx) {
        if (!ctx.isOpen("memory") || !memoryRefs) return;
        const r = memoryRefs;
        if (data.type === "memory_entries") return renderMemoryEntries(data, ctx);
        if (["knowledge_info", "knowledge_saved", "knowledge_scanned"].includes(data.type)) return renderKnowledge(data, ctx);
        if (data.type === "knowledge_results") return renderKnowledgeResults(data, ctx);
        if (data.type === "knowledge_opened") return data.message ? status(knowledgeRefs && knowledgeRefs.resultStatus, data.message, data.ok ? "ok" : "warn") : undefined;
        if (data.type === "memory_note") return renderMemoryNote(data);
        if (data.type === "context_info") {
          const changed = JSON.stringify(r.areas) !== JSON.stringify(data.areas || []);
          renderMemoryAreas(data, ctx);
          if (changed) { r.areaNew.value = ""; status(r.areaStatus, ""); memoryExplore(ctx); }
          return;
        }
        if (data.type === "area_error") return status(r.areaStatus, data.text, "warn");
        if (data.type === "confirm_cancelled") {
          // Marketplace 3b: abgebrochen — eine Bereichs-Auswahl springt auf den gespeicherten Stand zurück
          if (data.action === "memory_change" || data.action === "area_merge") memoryExplore(ctx);
          return;
        }
        if (data.type === "memory_result") {
          const found = (data.copies || []).length ? ` Wörtlich noch in: ${data.copies.join(", ")} (dort bleibt der Text, die Suche überspringt ihn).` : "";
          status(r.explorerStatus, data.ok ? `${data.message}${found}${data.other_copies ? " Kopien können noch in Protokollen, Berichten und Backups liegen." : ""}` : data.error, data.ok ? "" : "warn");
          if (data.ok) clear(r.reader);
          memoryExplore(ctx);
          ctx.send({ type: "memory_get" });
          return;
        }
        r.vault.textContent = data.vault_path || "kein Vault konfiguriert";
        r.vaultBadge.textContent = data.vault_ok ? "verbunden" : "nicht gefunden";
        r.vaultBadge.className = `sp-badge ${data.vault_ok ? "on" : "err"}`;
        clear(r.stats);
        const rag = data.rag || {};
        const learning = data.learning || {};
        const rows = [
          ["Heutige Sitzung", `${data.session_messages || 0} Nachrichten`],
          ["Gelernte Skills", `${data.skills_count || 0}`],
          ["Codebase-RAG", rag.indexed ? `${rag.files || 0} Dateien · ${rag.chunks || 0} Abschnitte` : "noch nicht indexiert"],
          ["Lernzyklus", learning.last_run ? `${learning.new_examples || 0} neue Beispiele · ${formatDate(learning.last_run)}` : "noch nicht gelaufen"],
        ];
        for (const [k, v] of rows) r.stats.appendChild(h("div", { class: "sp-row between" }, [h("span", { class: "sp-muted", text: k }), h("span", { text: v })]));
        clear(r.folders);
        for (const f of data.folders || []) r.folders.appendChild(h("li", { class: "sp-row between" }, [h("span", { text: f.name }), h("span", { class: "sp-muted", text: `${f.notes} Notizen` })]));
        if (!(data.folders || []).length) r.folders.appendChild(h("li", { class: "sp-empty", text: "Keine Notizen gefunden." }));
        clear(r.recent);
        for (const n of data.recent_notes || []) r.recent.appendChild(h("li", { class: "sp-row between" }, [h("span", { class: "sp-mono sp-grow", text: n.path }), h("span", { class: "sp-muted", text: n.time })]));
        if (!(data.recent_notes || []).length) r.recent.appendChild(h("li", { class: "sp-empty", text: "—" }));
      },
    });

    // ================================================================
    // Meldungen — aktive Systemmeldungen + Verlauf
    // ================================================================
    // E.7 (2026-11-14): Priorität, Verlauf über Neustarts (memory/notices.json), Präferenzen. Freigaben werden
    // nie über dieses Panel beantwortet und von keiner Einstellung versteckt.
    let noticesRefs = null;
    const NOTICE_SHOW = [["niedrig", "alles"], ["normal", "ab normal"], ["hoch", "nur hoch"]];
    const NOTICE_TELEGRAM = [["aus", "aus"], ["niedrig", "alles"], ["normal", "ab normal"], ["hoch", "nur hoch"]];
    const PRIORITY_KIND = { hoch: "err", normal: "warn", niedrig: "" };
    const MAX_NOTICE_CARDS = 50;
    // Zieldatei 38.5 (2026-11-21, PROTOTYP): zentrale Steuerung proaktiver Hinweise — Pause, aus, Stimme, Ruhezeiten,
    // Höchstzahl pro Tag, Themen. "p" ist nur Anzeige (pausiert), nicht wählbar.
    const HINT_MODE = [["0", "an"], ["1", "1 Std. Pause"], ["8", "8 Std. Pause"], ["24", "24 Std. Pause"], ["aus", "aus"]];
    const HINT_QUIET = [["", "keine"], ["22:00-07:00", "22–7 Uhr"], ["23:00-07:00", "23–7 Uhr"], ["21:00-08:00", "21–8 Uhr"]];
    const HINT_MAX = [["0", "unbegrenzt"], ["3", "3"], ["5", "5"], ["8", "8"], ["12", "12"], ["20", "20"]];
    register("notices", {
      title: "Meldungen",
      subtitle: "Hardware und Anbieter, Aufgaben, Ziel-Erinnerungen, Freigaben, Sicherheit",
      messages: ["notices_list", "notices_prefs_result", "system_notice", "system_notice_clear", "notice_logged"],
      open(ctx) {
        const prefSelect = (label, options, key) => {
          const el = h("select", { class: "sp-select", attrs: { "aria-label": label } }, options.map(([v, l]) => h("option", { value: v, text: l })));
          el.addEventListener("change", () => ctx.send({ type: "notices_prefs_set", [key]: el.value }));
          return el;
        };
        const show = prefSelect("Im Chat zeigen", NOTICE_SHOW, "min_priority");
        const telegram = prefSelect("An Telegram weiterleiten", NOTICE_TELEGRAM, "telegram_priority");
        const statusEl = h("div", { class: "sp-status" });
        const filter = h("select", { class: "sp-select", attrs: { "aria-label": "Kategorie" } }, [h("option", { value: "", text: "Alle Kategorien" })]);
        const active = h("ul", { class: "sp-list" });
        const recent = h("ul", { class: "sp-list" });
        const choose = (label, options) => h("select", { class: "sp-select", attrs: { "aria-label": label } }, options.map(([v, l]) => h("option", { value: v, text: l })));
        const mode = choose("Proaktive Hinweise", HINT_MODE);
        mode.prepend(h("option", { value: "p", text: "pausiert", attrs: { disabled: "" } }));
        mode.addEventListener("change", () => ctx.send(mode.value === "aus"
          ? { type: "proactive_set", enabled: false }
          : { type: "proactive_set", enabled: true, pause_hours: Number(mode.value) }));
        const quiet = choose("Ruhezeiten", HINT_QUIET);
        quiet.addEventListener("change", () => ctx.send({ type: "proactive_set", quiet_hours: quiet.value }));
        const maxDay = choose("Höchstens pro Tag", HINT_MAX);
        maxDay.addEventListener("change", () => ctx.send({ type: "proactive_set", max_per_day: Number(maxDay.value) }));
        const speak = switchInput(true, (on) => ctx.send({ type: "proactive_set", speak: on }), "Hinweise sprechen");
        const hintState = h("div", { class: "sp-muted sp-small" });
        const kinds = h("div", { class: "sp-list" });
        noticesRefs = { active, recent, show, telegram, status: statusEl, filter, data: null, mode, quiet, maxDay, speak, hintState, kinds, ctx };
        filter.addEventListener("change", () => noticesRefs.data && renderNotices(noticesRefs.data));
        ctx.body.append(
          section("Proaktive Hinweise", [
            h("div", { class: "sp-row between" }, [h("span", { text: "Hinweise" }), mode]),
            h("div", { class: "sp-row between" }, [h("span", { text: "Sprechen (sonst nur Text)" }), speak.el]),
            h("div", { class: "sp-row between" }, [h("span", { text: "Ruhezeiten" }), quiet]),
            h("div", { class: "sp-row between" }, [h("span", { text: "Höchstens pro Tag" }), maxDay]),
            hintState,
            h("div", { class: "sp-muted sp-small", text: "Themen — ausgeschaltete warten nicht, sie entfallen:" }),
            kinds,
            h("div", { class: "sp-muted sp-small", text: "Ein Hinweis handelt nie selbst. Im Schlafmodus, in Pausen und Ruhezeiten wartet er; im Standby kommt er nur als Text. Budget-Warnungen zählen nicht zur Höchstzahl." }),
          ]),
          section("Einstellungen", [
            h("div", { class: "sp-row between" }, [h("span", { text: "Im Chat zeigen" }), show]),
            h("div", { class: "sp-row between" }, [h("span", { text: "An Telegram weiterleiten" }), telegram]),
            h("div", { class: "sp-muted sp-small", text: "Leise Meldungen stehen nur hier und in der Activity. Rückfragen und Freigaben erscheinen immer und werden nie weitergeleitet — Zahlungen und Ziel-Vorschläge haben eigene Knöpfe." }),
            statusEl,
          ]),
          section("Aktiv", [active], h("button", { class: "sp-btn", type: "button", text: "Aktualisieren", on: { click: () => ctx.send({ type: "notices_get" }) } })),
          section("Verlauf", [h("div", { class: "sp-row" }, [filter]), recent])
        );
        ctx.send({ type: "notices_get" });
      },
      onMessage(data, ctx) {
        if (!ctx.isOpen("notices") || !noticesRefs) return;
        if (data.type === "notices_prefs_result") {
          status(noticesRefs.status, data.message || "", data.ok ? "ok" : "err");
          setNoticePrefs(data.prefs);
          setProactivePrefs(data.proactive);
          return;
        }
        if (data.type !== "notices_list") {
          ctx.send({ type: "notices_get" }); // neue/aufgehobene Meldung -> Liste neu holen
          return;
        }
        noticesRefs.data = data;
        setNoticePrefs(data.prefs);
        setProactivePrefs(data.proactive);
        const filter = noticesRefs.filter;
        if (filter.children.length <= 1) {
          for (const [key, label] of Object.entries(data.categories || {})) filter.appendChild(h("option", { value: key, text: label }));
        }
        renderNotices(data);
      },
    });
    function setNoticePrefs(prefs) {
      if (!prefs || !noticesRefs) return;
      noticesRefs.show.value = prefs.min_priority || "niedrig";
      noticesRefs.telegram.value = prefs.telegram_priority || "aus";
    }
    function setProactivePrefs(p) {
      if (!p || !noticesRefs) return;
      const r = noticesRefs;
      r.mode.value = !p.enabled ? "aus" : p.paused_until ? "p" : "0";
      if (![...r.quiet.options].some((o) => o.value === (p.quiet_hours || ""))) r.quiet.appendChild(h("option", { value: p.quiet_hours, text: p.quiet_hours }));
      r.quiet.value = p.quiet_hours || "";
      if (![...r.maxDay.options].some((o) => o.value === String(p.max_per_day))) r.maxDay.appendChild(h("option", { value: String(p.max_per_day), text: String(p.max_per_day) }));
      r.maxDay.value = String(p.max_per_day);
      r.speak.input.checked = p.speak !== false;
      const state = !p.enabled ? "Aus" : p.paused_until ? `Pausiert bis ${formatDate(p.paused_until)}` : "An";
      r.hintState.textContent = `${state} · heute ${p.today || 0} von ${p.max_per_day ? p.max_per_day : "unbegrenzt"}`;
      const muted = new Set(p.muted || []);
      clear(r.kinds);
      for (const [kind, label] of Object.entries(p.kinds || {})) {
        const sw = switchInput(!muted.has(kind), (on) => {
          if (on) muted.delete(kind); else muted.add(kind);
          r.ctx.send({ type: "proactive_set", muted: [...muted] });
        }, label);
        r.kinds.appendChild(h("div", { class: "sp-row between" }, [h("span", { text: label }), sw.el]));
      }
    }
    function renderNotices(data) {
      const levelKind = { warning: "warn", error: "err", ok: "on", info: "cyan" };
      const categories = data.categories || {};
      const fill = (list, items, empty) => {
        clear(list);
        if (!items.length) list.appendChild(h("li", { class: "sp-empty", text: empty }));
        for (const n of items.slice(0, MAX_NOTICE_CARDS)) {
          const badges = [badge(n.level || "info", levelKind[n.level] || "")];
          if (n.priority) badges.push(badge(n.priority, PRIORITY_KIND[n.priority] || ""));
          if (categories[n.category]) badges.push(badge(categories[n.category], ""));
          if (n.count > 1) badges.push(badge(`×${n.count}`, ""));
          if (n.expired) badges.push(badge("abgelaufen", ""));
          // 38.3: warum der Hinweis kam, worauf er beruht, und eine Rückmeldung (nur Signal, ändert keine Einstellung)
          const why = [n.reason && `Ausgelöst: ${n.reason}`, n.basis && `Grundlage: ${n.basis}`].filter(Boolean).join(" · ");
          const rate = n.id && n.category === "hinweis"
            ? h("div", { class: "sp-row" }, (data.feedback || ["hilfreich", "unnötig", "falsch"]).map((v) => h("button", {
              class: "sp-btn", type: "button", text: v, attrs: { "aria-pressed": n.feedback === v ? "true" : "false" },
              on: { click: () => noticesRefs.ctx.send({ type: "notice_feedback", id: n.id, value: v }) },
            })).concat(n.feedback ? [h("span", { class: "sp-muted sp-small", text: `Rückmeldung: ${n.feedback}` })] : []))
            : null;
          list.appendChild(h("li", { class: "sp-card" }, [
            h("div", { class: "sp-row between" }, [h("div", { class: "sp-row" }, badges), h("span", { class: "sp-muted sp-small", text: formatDate(n.timestamp) })]),
            h("div", { text: n.text || "" }),
            why ? h("div", { class: "sp-muted sp-small", text: why }) : null,
            rate,
          ]));
        }
      };
      const wanted = noticesRefs.filter.value;
      const recent = (data.recent || []).filter((n) => !wanted || n.category === wanted);
      fill(noticesRefs.active, data.active || [], "Alles in Ordnung — keine aktiven Meldungen.");
      fill(noticesRefs.recent, recent, wanted ? "Keine Meldungen in dieser Kategorie." : "Noch keine Meldungen.");
    }

    // ================================================================
    // Privacy — was lokal bleibt, was hinausgehen darf (Zieldatei Anhang E.1, 2026-11-13).
    // Regeln nur lesen: sie stehen in der Datenschleuse (Sicherheitskern), Schalter in Settings/Models.
    // Dazu Backup, Export und Wiederherstellung (Zieldatei 27.5, PROTOTYP 2026-11-17) — ändert keine Einstellung direkt.
    // ================================================================
    let privacyRefs = null;
    register("privacy", {
      title: "Privacy",
      subtitle: "Was lokal bleibt und was den Rechner verlassen darf",
      messages: ["privacy_info", "backup_list", "backup_result", "function_test_result", "confirm_cancelled"],
      open(ctx) {
        const mode = h("div", { class: "sp-list" });
        const classes = h("ul", { class: "sp-list" });
        const local = h("ul", { class: "sp-list" });
        const outbound = h("ul", { class: "sp-list" });
        // Zieldatei 44.2/44.3 (PROTOTYP 2026-11-21): Speicherorte, Übertragungen, Freigaben — nur lesen
        const stores = h("ul", { class: "sp-list" });
        const transfers = h("ul", { class: "sp-list" });
        const grants = h("ul", { class: "sp-list" });
        const backups = h("ul", { class: "sp-list" });
        const backupStatus = h("div", { class: "sp-status" });
        const plan = h("ul", { class: "sp-list" });
        const backupFolder = h("p", { class: "sp-muted sp-small" });
        const withLog = h("input", { type: "checkbox", attrs: { "aria-label": "Gesprächsprotokoll einschließen" } });
        const withDerived = h("input", { type: "checkbox", attrs: { "aria-label": "Abgeleitete Daten mitsichern" } });
        // Bereiche wie backend/services/backup.py DEFAULT_AREAS — gelten fürs Erstellen und fürs Wiederherstellen
        const areaBoxes = [["vault", "Vault (Gedächtnis, Ziele, Skills)"], ["memory", "Trinity-Zustand"], ["settings", "Einstellungen ohne Keys"],
          ["extensions", "Erweiterungen"], ["config", "App-Liste und Aussprache"]].map(([id, label]) => {
          const box = h("input", { type: "checkbox", attrs: { "aria-label": label } });
          box.checked = true;
          return { id, box, el: h("label", { class: "sp-row" }, [box, h("span", { text: label })]) };
        });
        const chosenAreas = () => areaBoxes.filter((a) => a.box.checked).map((a) => a.id);
        privacyRefs = { mode, classes, local, outbound, stores, transfers, grants, backups, backupStatus, plan, backupFolder, chosenAreas };
        const createBtn = h("button", { class: "sp-btn", type: "button", text: "Backup erstellen", on: { click: () => {
          status(backupStatus, "Erstelle Backup …");
          ctx.send({ type: "backup_create", areas: chosenAreas(), interactions: withLog.checked, derived: withDerived.checked });
        } } });
        mode.appendChild(h("div", { class: "sp-muted", text: "Lade …" }));
        ctx.body.append(
          section("Betriebsmodell", [mode], h("button", { class: "sp-btn", type: "button", text: "Aktualisieren", on: { click: () => ctx.send({ type: "privacy_get" }) } })),
          section("Datenschleuse — wohin welche Daten dürfen", [
            classes,
            h("p", { class: "sp-muted sp-small", text: "Schlüssel und settings.json gehen nie hinaus. Ändern nur durch dich in settings.json (Sicherheitskern)." }),
          ]),
          section("Bleibt auf diesem Rechner", [local]),
          section("Dienste mit Verbindung nach außen", [
            outbound,
            h("p", { class: "sp-muted sp-small", text: "Abschalten im Settings-Panel, Cloud-Anbieter und Keys im Models-Panel." }),
          ]),
          section("Datenarten und Speicherorte", [stores]),
          section("Übertragungen nach außen", [
            transfers,
            h("p", { class: "sp-muted sp-small", text: "Aus dem Protokoll der Datenschleuse, letzte 30 Tage. Inhalte werden hier nie gezeigt, nur Anbieter, Zweck und Umfang." }),
          ]),
          section("Aktive Freigaben", [
            grants,
            h("p", { class: "sp-muted sp-small", text: "Ändern in den Panels Settings (Ordner), Extensions, Connect und Agents." }),
          ]),
          section("Datenschutzhinweis", [
            h("button", { class: "sp-btn", type: "button", text: "DATENSCHUTZ.md öffnen", on: { click: () => ctx.send({ type: "privacy_open_doc" }) } }),
          ]),
          section("Backup und Wiederherstellung", [
            h("p", { class: "sp-muted sp-small", text: "Sichert Vault, Gedächtnis, Erweiterungen und Einstellungen — ohne Keys, PIN und Freigaben. Jedes Backup wird nach dem Erstellen probeweise entpackt und geprüft." }),
            h("div", { class: "sp-list" }, areaBoxes.map((a) => a.el)),
            h("label", { class: "sp-row" }, [withLog, h("span", { text: "Gesprächsprotokoll einschließen (nur Export, wird nicht zurückgespielt)" })]),
            h("label", { class: "sp-row" }, [withDerived, h("span", { text: "Abgeleitete Daten mitsichern (Suchindex — wird beim Wiederherstellen nie zurückgespielt, sondern neu erzeugt)" })]),
            backupStatus,
            plan,
            backups,
            backupFolder,
          ], h("span", {}, [createBtn, h("button", { class: "sp-btn", type: "button", text: "Funktion prüfen", on: { click: () => {
            status(backupStatus, "Prüfe Trinity …");
            ctx.send({ type: "function_test" });
          } } })]))
        );
        ctx.send({ type: "privacy_get" });
        ctx.send({ type: "backup_list" });
      },
      onMessage(data, ctx) {
        if (!ctx.isOpen("privacy") || !privacyRefs) return;
        const r = privacyRefs;
        const line = (label, value, kind) => h("li", { class: "sp-row between" }, [h("span", { text: label }), badge(value, kind)]);
        if (data.type === "confirm_cancelled") {          // Marketplace 3b
          if (data.action === "backup_restore") status(r.backupStatus, "Abgebrochen.");
          return;
        }
        if (data.type === "function_test_result") {        // 44.4: nach einer Migration prüfen, ob Trinity arbeitet
          status(r.backupStatus, data.skipped ? "Funktionstest ist ausgeschaltet (setup.function_test)." : data.ready ? "Trinity ist bereit." : "Nicht alles bereit, Details unten.", data.ready ? "ok" : "err");
          clear(r.plan);
          for (const c of data.checks || []) r.plan.appendChild(line(c.detail ? `${c.label} — ${c.detail}` : c.label, c.ok ? "ok" : "fehlt", c.ok ? "on" : "err"));
          return;
        }
        if (data.type === "backup_list" || data.type === "backup_result") {
          if (data.type === "backup_result") {
            const text = data.ok
              ? { create: `Backup erstellt: ${data.name} (${data.files} Dateien${(data.skipped || []).length ? `, ${data.skipped.length} übersprungen: ${data.skipped.map((s) => `${s.path} (${s.reason})`).slice(0, 3).join(", ")}` : ""}).`, check: `Backup in Ordnung (${data.files} Dateien).`, restore: `Wiederhergestellt: ${(data.areas || []).join(", ")}, ${(data.settings_restored || []).length} Einstellungen${(data.settings_rejected || []).length ? ` (${data.settings_rejected.length} nicht übernommen, im Panel selbst einschalten)` : ""}${(data.not_restored || []).length ? `; nicht zurückgespielt: ${data.not_restored.join(", ")} (Programmpfade)` : ""}${data.derived_skipped ? `; ${data.derived_skipped} Suchindex-Dateien übersprungen, werden neu erzeugt` : ""}. Nachprüfung: ${data.check_after ? (data.check_after.ok ? `${data.check_after.files} Dateien wie im Backup` : `${data.check_after.problems.length} Abweichungen, siehe unten`) : "nicht gelaufen"}. Sicherung vorher: ${data.safety_backup}. Bitte Trinity neu starten, danach „Funktion prüfen“.`, plan: "Prüfung vor der Migration, Ergebnis unten (nichts geändert)." }[data.action] || "Erledigt."
              : (data.error || (data.problems || []).join(" · ") || "Fehlgeschlagen.");
            status(r.backupStatus, text, data.ok ? "ok" : "err");
            clear(r.plan);
            if (data.ok && data.action === "plan") {       // 44.4 vor der Migration: was kommt mit, was fehlt hier
              for (const a of data.areas || []) r.plan.appendChild(line(`${a.area}: ${a.files} Dateien${a.derived ? `, davon ${a.derived} abgeleitet` : ""}`, a.restore ? "kommt zurück" : "nur Export", a.restore ? "on" : "warn"));
              if (data.settings && data.settings.restored !== undefined) r.plan.appendChild(line(`Einstellungen: ${data.settings.restored} Panel-Schalter kommen zurück, ${data.settings.kept_here} bleiben wie hier`, "Einstellungen", "on"));
              for (const p of data.paths || []) r.plan.appendChild(line(`Pfad in ${p.key} (${p.count}×) — hier neu einstellen`, p.unchecked ? "Netzpfad, nicht geprüft" : p.missing ? `${p.missing} fehlt hier` : "vorhanden", p.missing || p.unchecked ? "warn" : "on"));
              for (const c of data.components || []) r.plan.appendChild(line(c.label, c.ok === null ? "unbekannt" : c.ok ? "da" : "fehlt", c.ok ? "on" : "warn"));
              r.plan.appendChild(h("li", { class: "sp-muted sp-small", text: `Kommt nie mit: ${(data.never || []).join(", ")}.` }));
            }
            if (data.ok && data.action === "restore" && data.check_after) {
              for (const p of (data.check_after.problems || []).slice(0, 10)) r.plan.appendChild(h("li", { class: "sp-small", text: p }));
            }
          }
          if (data.enabled === false) status(r.backupStatus, "Backup ist ausgeschaltet (backup.enabled).", "err");
          r.backupFolder.textContent = data.folder ? `Ordner: ${data.folder} — ein Backup von einem anderen Rechner hier hineinkopieren, dann erscheint es in der Liste. Bewahre eine Kopie an einem zweiten Ort auf.` : "";
          clear(r.backups);
          if (!(data.backups || []).length) r.backups.appendChild(h("li", { class: "sp-muted", text: "Noch kein Backup." }));
          for (const b of data.backups || []) {
            r.backups.appendChild(h("li", { class: "sp-row between" }, [
              h("span", { class: "sp-mono sp-small", text: `${b.name} · ${Math.max(1, Math.round((b.size || 0) / 1024))} KB · ${formatDate(b.created)}` }),
              h("span", {}, [
                h("button", { class: "sp-btn", type: "button", text: "Prüfen", on: { click: () => {
                  status(r.backupStatus, "Prüfe …");
                  ctx.send({ type: "backup_check", name: b.name });
                } } }),
                h("button", { class: "sp-btn", type: "button", text: "Vor Migration prüfen", on: { click: () => {
                  status(r.backupStatus, "Prüfe vor der Migration …");
                  ctx.send({ type: "backup_plan", name: b.name });
                } } }),
                h("button", { class: "sp-btn", type: "button", text: "Wiederherstellen", on: { click: () => {
                  // Marketplace 3b: die Rückfrage zeigt Electron Main (Stufe B, confirm_offer)
                  status(r.backupStatus, "Warte auf Bestätigung …");
                  ctx.send({ type: "backup_restore", name: b.name, areas: r.chosenAreas() });
                } } }),
              ]),
            ]));
          }
          return;
        }
        const row = (label, value, kind) => h("li", { class: "sp-row between" }, [h("span", { text: label }), kind === undefined ? h("span", { class: "sp-muted", text: value }) : badge(value, kind)]);
        clear(r.mode);
        const local = data.operating_mode === "local";
        // Werte wie im Setup (local/mixed/cloud); leer = nie gewählt — nicht als „Lokal“ ausgeben (Befund 2026-11-14)
        const modeLabel = { local: "Lokal", mixed: "Gemischt", cloud: "Cloudbasiert" }[data.operating_mode] || "Nicht gewählt";
        r.mode.append(
          h("div", { class: "sp-row between" }, [h("span", { text: "Betriebsmodell" }), badge(modeLabel, local ? "on" : "warn")]),
          h("div", { class: "sp-row between" }, [h("span", { text: "Datenschleuse" }), badge(data.gate_enabled ? "aktiv" : "aus", data.gate_enabled ? "on" : "err")]),
          h("div", { class: "sp-row between" }, [h("span", { text: "Aktive Cloud-Anbieter" }), h("span", { class: "sp-muted", text: (data.cloud_active || []).join(", ") || "keine — alles lokal" })])
        );
        clear(r.classes);
        for (const c of data.classes || []) {
          const where = c.providers === null ? "jeder eingeschaltete Anbieter" : (c.providers || []).join(", ") || "bleibt lokal";
          r.classes.appendChild(row(c.label, c.note ? `${where} · ${c.note}` : where));
        }
        clear(r.local);
        for (const l of data.local || []) r.local.appendChild(h("li", { class: "sp-row between" }, [h("span", { text: l.label }), h("span", { class: "sp-mono sp-small", text: l.path || "lokal" })]));
        clear(r.outbound);
        for (const o of data.outbound || []) r.outbound.appendChild(row(o.note ? `${o.label} (${o.note})` : o.label, o.on ? "an" : "aus", o.on ? "warn" : "on"));
        // 44.2: Speicherorte je Datenart — Zugangsdaten nur als Anzahl
        const kinds = { original: "Original", memory: "Gedächtnis", derived: "abgeleitet", temp: "temporär", config: "Konfiguration", secrets: "Zugangsdaten" };
        clear(r.stores);
        for (const s of data.stores || []) {
          const size = s.count !== undefined ? String(s.count) : !s.exists ? "nicht vorhanden" : `${s.files}${s.capped ? "+" : ""} Dateien · ${s.kb} KB${s.updated ? ` · ${formatDate(s.updated)}` : ""}`;
          r.stores.appendChild(h("li", { class: "sp-row between" }, [
            h("span", {}, [badge(kinds[s.kind] || s.kind), h("span", { text: ` ${s.label}` }), s.note ? h("span", { class: "sp-muted sp-small", text: ` — ${s.note}` }) : null]),
            h("span", { class: "sp-mono sp-small", text: size, attrs: s.path ? { title: s.path } : {} }),
          ]));
        }
        // 44.3: Übertragungen nach außen — nur Anbieter, Zweck, Umfang (das Backend schickt keine Inhalte)
        const t = data.transfers || {};
        clear(r.transfers);
        if (!t.total) r.transfers.appendChild(h("li", { class: "sp-muted", text: `Keine in den letzten ${t.days || 30} Tagen.` }));
        for (const p of t.providers || []) r.transfers.appendChild(row(p.provider, `${p.sent} gesendet · ${p.blocked} geblockt`));
        for (const e of t.recent || []) {
          r.transfers.appendChild(h("li", { class: "sp-row between sp-small" }, [
            h("span", { class: "sp-mono", text: formatDate(e.time) }),
            h("span", { class: "sp-muted", text: [e.provider, e.model, e.task_type, e.decision, e.chars_after !== undefined ? `${e.chars_after} Zeichen` : "", e.redactions ? `${e.redactions} bereinigt` : ""].filter(Boolean).join(" · ") }),
          ]));
        }
        // 44.3: aktive Freigaben und seit wann
        clear(r.grants);
        if (!(data.grants || []).length) r.grants.appendChild(h("li", { class: "sp-muted", text: "Keine aktiven Freigaben." }));
        for (const g of data.grants || []) {
          r.grants.appendChild(h("li", { class: "sp-row between" }, [
            h("span", { text: `${g.label} — ${g.detail}` }),
            h("span", { class: "sp-muted sp-small", text: g.since ? `${g.note || "seit"} ${formatDate(g.since)}` : g.note }),
          ]));
        }
      },
    });
  }

  function register(id, def) {
    registry.set(id, def);
  }

  // Alles, was panel-*.js über `P.<name>` nutzt, muss hier stehen (geprüft in
  // electron/test/panels.test.js — real gefunden: fehlte `section`, brachen
  // Skills/Models/Connections beim Öffnen mit "P.section is not a function").
  window.TrinityPanels = { register, create, h, icon, clear, comingSoon, section, badge, status, switchInput, formatDate };
  registerCorePanels();
})();
