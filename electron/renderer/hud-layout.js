// HUD-Layout „Titanium Copper“ (2026-11-09, Nutzer-Auftrag: PDF „Trinity · HUD Redesign“).
//
// Hält die Teile des HUD zusammen, die nur Darstellung sind: Uhr, Moduslabel (Ambient/Interaction), die drei
// Chat-Zustände (kompakt, erweitert, Chatbereich), die kompakte linke Sidebar und die rechte Sidebar „System“ bzw.
// „Kontext dieser Unterhaltung“. Die rechte Sidebar zeigt NUR echte Daten (dashboard_data, Meldungen, Aufgaben,
// graph_state, Antworten) — ohne Quelle bleibt ein Abschnitt weg, statt Beispieldaten zu zeigen.
// Die reinen Hilfsfunktionen unten sind ohne DOM testbar (electron/test/hud-layout.test.js).
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  } else {
    root.TrinityHud = api;
  }
})(typeof self !== "undefined" ? self : this, function () {
  const STATE_TEXT = { idle: "Bereit", listening: "Hört zu", thinking: "Denkt nach", speaking: "Spricht" };
  const MODE_TEXT = { local: "Lokal", mixed: "Gemischt", cloud: "Cloudbasiert" };
  const IDLE_COLLAPSE_MS = 90000;
  const MAX_ACTIVITY = 6;
  const MAX_INPUT_PX = 140; // ca. 6 Zeilen à 22 px, danach scrollt das Feld
  // E.1: Symbol, Tooltip und Status nennen den betroffenen Kanal eindeutig — [an, stumm]
  const MUTE_TEXT = {
    mic: [
      { label: "Mikrofon stumm schalten", title: "Mikrofon an: Trinity hört zu. Klicken schaltet das Mikrofon stumm (Win+J nimmt weiter auf)." },
      { label: "Mikrofon einschalten", title: "Mikrofon stumm: Trinity hört nicht zu. Win+J nimmt einmal auf. Klicken schaltet das Mikrofon wieder ein." },
    ],
    voice: [
      { label: "Stimme stumm schalten", title: "Stimme an: Trinity spricht die Antworten. Klicken zeigt Antworten nur als Text." },
      { label: "Stimme einschalten", title: "Stimme stumm: Antworten nur als Text. Klicken schaltet die Stimme wieder ein." },
    ],
  };
  // Zieldatei 30.6 Kill Switch — [läuft, angehalten]
  const HALT_TEXT = [
    { label: "Alles stoppen", title: "Alles stoppen: bricht Aufgaben, Workflows, Lernsitzungen und das Sprechen ab und startet nichts Neues im Hintergrund, bis du wieder klickst oder „weiter“ sagst." },
    { label: "Weitermachen", title: "Trinity ist angehalten: keine neue Arbeit im Hintergrund. Klicken oder „weiter“ sagen hebt das auf." },
  ];

  function stateText(state) {
    return STATE_TEXT[state] || STATE_TEXT.idle;
  }

  function formatClock(date) {
    const pad = (n) => String(n).padStart(2, "0");
    return `${pad(date.getHours())}:${pad(date.getMinutes())}`;
  }

  // relevant_now-Karten nach Abschnitt: Vault und Unbekanntes -> „Relevant now“, die anderen in ihren Abschnitt
  function splitCards(cards) {
    const out = { relevant: [], memory: [], models: [], selfdev: [] };
    for (const card of Array.isArray(cards) ? cards : []) {
      if (!card || typeof card !== "object") continue;
      const tag = String(card.tag || "").toLowerCase();
      if (tag === "memory") out.memory.push(card);
      else if (tag === "models") out.models.push(card);
      else if (tag === "self-dev") out.selfdev.push(card);
      else out.relevant.push(card);
    }
    return out;
  }

  // Modell-Knoten aus graph_state: lokale immer, Cloud-Modelle nur, wenn sie gerade arbeiten
  function modelLines(nodes) {
    const byName = new Map();   // ein Modell in zwei Rollen (Haupt- und Code-Modell) nur einmal zeigen
    for (const n of Array.isArray(nodes) ? nodes : []) {
      if (!n || n.type !== "model" || !(String(n.meta || "").startsWith("lokal") || n.state === "active")) continue;
      const line = { name: String(n.label || n.id), state: n.state === "active" ? "aktiv" : n.state === "error" ? "Fehler" : "idle",
        primary: String(n.meta || "").includes("standard") };
      const seen = byName.get(line.name);
      if (!seen) byName.set(line.name, line);
      else seen.primary = seen.primary || line.primary;
    }
    return [...byName.values()];
  }

  // Anteil lokaler Antworten aus den Modellzeilen („qwen2.5:7b · lokal“)
  function localShare(labels) {
    const list = labels.filter((l) => typeof l === "string" && l);
    if (!list.length) return null;
    return Math.round((100 * list.filter((l) => /lokal/i.test(l)).length) / list.length);
  }

  function modeText(mode) {
    return MODE_TEXT[mode] || "Nicht gewählt";   // leer = nie gewählt, kein vorgetäuschtes „Lokal“ (14.11.)
  }

  // Breakpoints nach Fensterbreite in DIP (PDF Seite 12)
  function breakpoint(width) {
    return { leftCompact: width < 1600, rightCompact: width < 1280 };
  }

  // ------------------------------------------------------------------ DOM
  function create(doc, opts = {}) {
    const $ = (id) => doc.getElementById(id);
    const panel = $("panel");
    const storage = opts.storage || null;
    const now = opts.now || (() => new Date());
    const el = (tag, cls, text) => {
      const node = doc.createElement(tag);
      if (cls) node.className = cls;
      if (text !== undefined) node.textContent = text;
      return node;
    };
    const clear = (node) => { while (node && node.firstChild) node.removeChild(node.firstChild); };
    const setText = (id, text) => { const node = $(id); if (node) node.textContent = text; };
    let turns = 0;          // Nutzer-Nachrichten dieser Unterhaltung
    let since = null;       // Uhrzeit der ersten Nachricht
    const labels = [];      // Modellzeilen der Antworten („qwen2.5:7b · lokal“)
    let primaryModel = "";  // Hauptmodell laut graph_state
    const store = {
      get(key) { try { return storage ? storage.getItem(key) : null; } catch (_e) { return null; } },
      set(key, value) { try { if (storage) storage.setItem(key, value); } catch (_e) { /* privat/gesperrt: egal */ } },
    };

    // --- Uhr
    const clock = $("tb-clock");
    const tick = () => { if (clock) clock.textContent = formatClock(now()); };
    tick();
    const clockTimer = opts.noTimers ? null : setInterval(tick, 15000);

    // --- Sprachzustand: sichtbar auf Deutsch, #state-label (IDLE/…) bleibt für waveform.js und Tests
    const stateLabel = $("state-label");
    let voiceText = null;
    if (stateLabel) {
      stateLabel.classList.add("sr-only");
      voiceText = el("span", "voice-text", stateText("idle"));
      stateLabel.parentNode.insertBefore(voiceText, stateLabel);
    }
    function onState(state) {
      if (voiceText) voiceText.textContent = stateText(state);
      $("composer")?.classList.toggle("listening", state === "listening");
    }

    // --- Breakpoints (PDF Seite 12): links kompakt unter 1600 DIP oder auf Wunsch, rechts kompakt unter 1280 DIP
    const compactBtn = $("rail-compact-btn");
    const rrToggle = $("rr-toggle");
    let userCompact = store.get("trinity.hud.compact") === "1";
    function applyLayout() {
      const width = (opts.window && opts.window.innerWidth) || 1600;
      const layout = breakpoint(width);
      const leftCompact = userCompact || layout.leftCompact;
      panel?.classList.toggle("side-l-compact", leftCompact);
      compactBtn?.setAttribute("aria-pressed", String(leftCompact));
      panel?.classList.toggle("side-r-compact", layout.rightCompact);
      if (!layout.rightCompact) setRightOpen(false);
    }
    function setRightOpen(on) {
      panel?.classList.toggle("rr-open", on);
      rrToggle?.setAttribute("aria-expanded", String(on));
    }
    compactBtn?.addEventListener("click", () => {
      userCompact = !userCompact;
      store.set("trinity.hud.compact", userCompact ? "1" : "0");
      applyLayout();
    });
    rrToggle?.addEventListener("click", () => setRightOpen(!panel.classList.contains("rr-open")));
    let resizeQueued = false;
    opts.window?.addEventListener?.("resize", () => {
      if (resizeQueued) return;
      resizeQueued = true;
      (opts.window.requestAnimationFrame || setTimeout)(() => { resizeQueued = false; applyLayout(); });
    });
    applyLayout();

    // --- rechte Sidebar: Abschnitte ein-/ausklappen (gemerkt)
    doc.querySelectorAll(".rr-sec").forEach((sec) => {
      const key = `trinity.hud.sec.${sec.dataset.sec}`;
      if (store.get(key) === "0") sec.classList.add("collapsed");
      sec.querySelector(".rr-h")?.addEventListener("click", () => {
        sec.classList.toggle("collapsed");
        store.set(key, sec.classList.contains("collapsed") ? "0" : "1");
      });
    });
    $("rr-notices")?.addEventListener("click", () => $("meldungen-btn")?.click());

    // --- Chat: Ambient <-> Interaction / Split / Workspace
    const modeLabel = $("mode-label");
    const rrTitle = $("rr-title");
    const resume = $("chat-resume");
    const transcript = $("transcript");
    let chatOpen = false;
    let idleTimer = null;
    let builderActive = false;
    let workspaceMode = "stage"; // "stage" | "split" | "workspace"
    function renderMode() {
      const modeNames = { stage: chatOpen ? "Interaction" : "Ambient", split: "Split · Workspace", workspace: "Workspace" };
      if (modeLabel) modeLabel.textContent = modeNames[workspaceMode] || (builderActive ? "Workspace" : chatOpen ? "Interaction" : "Ambient");
      if (rrTitle) rrTitle.textContent = chatOpen ? "Kontext dieser Unterhaltung" : "System";
      const conv = doc.querySelector('.rr-sec[data-sec="conversation"]');
      if (conv) conv.hidden = !chatOpen || turns === 0;
    }
    function armIdle() {
      if (opts.noTimers || workspaceMode === "split") return;
      clearTimeout(idleTimer);
      idleTimer = setTimeout(() => {
        if (workspaceMode === "split") return;
        // nach 90 s ohne Interaktion zurück in den Grundzustand — aber nie, während getippt wird
        if (doc.activeElement !== $("text-input") || !$("text-input").value) closeChat();
      }, IDLE_COLLAPSE_MS);
    }
    function openChat() {
      chatOpen = true;
      panel?.classList.add("chat-open");
      if (resume) resume.hidden = true;
      renderMode();
      armIdle();
      if (transcript) transcript.scrollTop = transcript.scrollHeight;
    }
    function closeChat() {
      if (!chatOpen) return;
      chatOpen = false;
      panel?.classList.remove("chat-open");
      if (resume) resume.hidden = !(transcript && transcript.childElementCount);
      renderMode();
    }
    $("chat-collapse")?.addEventListener("click", closeChat);
    resume?.addEventListener("click", openChat);
    doc.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && panel?.classList.contains("rr-open")) setRightOpen(false);
      else if (e.key === "Escape" && chatOpen && !doc.querySelector("#side-panel.open")) closeChat();
      // Ctrl+Space fokussiert die Eingabe (nur im Fenster — kein globales Kürzel, PDF Seite 12)
      if (e.key === " " && e.ctrlKey) {
        e.preventDefault();
        $("text-input")?.focus();
      }
    });

    // --- Eingabe: wächst mit dem Inhalt (bis ~6 Zeilen), „erweitert“ bei Anhang oder mehreren Zeilen
    const input = $("text-input");
    const composer = $("composer");
    function fitInput() {
      if (!input) return;
      input.style.height = "auto";
      const h = Math.min(input.scrollHeight, MAX_INPUT_PX);
      input.style.height = `${Math.max(32, h)}px`;
      const attached = Boolean($("attach-bar") && !$("attach-bar").hidden);
      composer?.classList.toggle("expanded", attached || input.value.includes("\n") || h > 40);
    }
    input?.addEventListener("input", () => { fitInput(); armIdle(); });
    // Anhang E.1 Audio-Mute: zwei getrennte Kanäle. Gezeigt wird nur, was das Backend bestätigt (mute_state).
    const mute = { mic: false, voice: false };
    const muteButtons = { mic: $("mic-btn"), voice: $("voice-btn") };
    function setMute(state) {
      for (const channel of Object.keys(MUTE_TEXT)) {
        if (state && typeof state[channel] === "boolean") mute[channel] = state[channel];
        const btn = muteButtons[channel];
        if (!btn) continue;
        const text = MUTE_TEXT[channel][mute[channel] ? 1 : 0];
        btn.setAttribute("aria-pressed", String(mute[channel]));
        btn.setAttribute("aria-label", text.label);
        btn.title = text.title;
      }
    }
    for (const channel of Object.keys(muteButtons)) {
      muteButtons[channel]?.addEventListener("click", () => opts.onMute?.(channel, !mute[channel]));
    }
    setMute();
    // Kill Switch: auch hier zeigt der Knopf nur, was das Backend bestätigt (halt_state)
    let halted = false;
    const haltBtn = $("halt-btn");
    function setHalt(state) {
      if (state && typeof state.halted === "boolean") halted = state.halted;
      if (!haltBtn) return;
      const text = HALT_TEXT[halted ? 1 : 0];
      haltBtn.setAttribute("aria-pressed", String(halted));
      haltBtn.setAttribute("aria-label", text.label);
      haltBtn.title = text.title;
    }
    haltBtn?.addEventListener("click", () => opts.onHalt?.(!halted));
    setHalt();

    // --- Unterhaltung (rechte Sidebar im Interaction-Modus)
    function renderConversation() {
      const box = $("rr-conversation");
      if (!box) return;
      clear(box);
      const stats = el("div", "rr-stats");
      const share = localShare(labels);
      // nur Werte, die es wirklich gibt: ohne Modellzeile (ui.show_model_label aus) das Hauptmodell aus graph_state
      const model = labels.length ? labels[labels.length - 1].split(" · ")[0] : primaryModel;
      const items = [["Turns", String(turns)]];
      if (model) items.push(["Modell", model]);
      if (share !== null) items.push(["Lokal", `${share} %`]);
      for (const [k, v] of items) {
        const s = el("div", "rr-stat");
        s.append(el("span", "meta", k), el("b", null, v));
        stats.appendChild(s);
      }
      box.appendChild(stats);
      const sinceEl = $("rr-conv-since");
      if (sinceEl) sinceEl.textContent = since ? `seit ${since}` : "";
    }
    function onMessage(data) {
      if (!data || (data.role !== "user" && data.role !== "trinity")) return;
      if (!since) since = formatClock(now());
      if (data.role === "user") turns += 1;
      if (data.role === "trinity" && typeof data.model_label === "string" && data.model_label) labels.push(data.model_label);
      renderConversation();
      openChat();
    }

    // --- Activity heute (E.7, 2026-11-14: aus dem Meldungs-Verlauf des Backends, übersteht den Neustart)
    let activity = [];
    const entryDate = (entry) => { const d = new Date(entry && entry.timestamp); return Number.isNaN(d.getTime()) ? now() : d; };
    function addActivity(text, when) {
      if (!text) return;
      activity.unshift({ time: formatClock(when || now()), text: String(text) });
      activity.length = Math.min(activity.length, MAX_ACTIVITY);
      renderActivity();
    }
    function onActivity(entry) {
      if (entry && entry.text) addActivity(shortText(entry.text), entryDate(entry));
    }
    function seedActivity(items) {
      const today = now().toDateString();
      activity = (Array.isArray(items) ? items : [])
        .filter((e) => e && e.text && entryDate(e).toDateString() === today)
        .slice(0, MAX_ACTIVITY)
        .map((e) => ({ time: formatClock(entryDate(e)), text: shortText(e.text) }));
      renderActivity();
    }
    function renderActivity() {
      const box = $("rr-activity");
      if (!box) return;
      clear(box);
      for (const item of activity) {
        const row = el("div", "rr-act");
        row.append(el("time", null, item.time), el("span", null, item.text));
        box.appendChild(row);
      }
    }
    const shortText = (text) => { const t = String(text || "").split(/[.!?—]\s/)[0]; return t.length > 70 ? `${t.slice(0, 68)}…` : t; };
    function onNotice(data) {
      onActivity(data);
      if (data && (data.level === "warning" || data.level === "error")) openChat();
    }
    function setNoticeCount(count) {
      const c = $("rr-count-notices");
      if (c) {
        c.textContent = count ? `${count} · offen` : "0 · leise";
        c.classList.toggle("hot", count > 0);
      }
    }

    // --- dashboard_data: Karten in ihre Abschnitte, Footer, Vault-Status
    function cardRows(box, cards) {
      clear(box);
      for (const card of cards) {
        const line = el("div", "rr-line");
        line.append(el("span", null, card.title || ""), el("span", "rr-v", card.time || ""));
        box.appendChild(line);
        if (card.desc) box.appendChild(el("div", "rn-desc", card.desc));
      }
    }
    function onDashboardData(data) {
      const parts = splitCards(data && data.relevant_now);
      const sections = { memory: parts.memory, selfdev: parts.selfdev };
      for (const [name, cards] of Object.entries(sections)) {
        const sec = doc.querySelector(`.rr-sec[data-sec="${name}"]`);
        const box = $(`rr-${name}`);
        // Anhang E.1: Memory bleibt sichtbar und sagt, dass noch nichts gemerkt wurde; Self-Dev nur bei Inhalt
        if (sec) sec.hidden = cards.length === 0 && name !== "memory";
        if (box) cardRows(box, cards);
        if (box && !cards.length && name === "memory") box.appendChild(el("div", "rr-empty", "Noch nichts Neues gemerkt."));
        const count = $(`rr-count-${name}`);
        if (count) count.textContent = cards.length ? String(cards.length) : "";
      }
      const vault = (data && data.relevant_now || []).find((c) => String(c.tag).toLowerCase() === "vault");
      const vaultStat = $("stat-vault");
      if (vaultStat) vaultStat.hidden = !vault;
      setText("stat-vault-value", "verbunden");
      setText("rr-count-relevant", parts.relevant.length ? String(parts.relevant.length) : "");
      if (data && typeof data.operating_mode === "string") {
        const name = modeText(data.operating_mode);
        setText("user-name", name);
        setText("user-avatar", name.charAt(0));
        setText("user-meta", data.version ? `Betriebsmodell · v${data.version}` : "Betriebsmodell");
      }
      return parts.relevant; // „Relevant now“ rendert app.js weiter selbst (renderRelevantNow)
    }

    // --- graph_state: Modelle (Abschnitt + Topbar)
    function onGraphState(data) {
      const lines = modelLines(data && data.nodes);
      const box = $("rr-models");
      if (box && lines.length) {
        clear(box);
        for (const m of lines) {
          const line = el("div", "rr-line");
          line.append(el("span", null, m.name), el("span", "rr-v", m.primary ? `Hauptmodell · ${m.state}` : m.state));
          box.appendChild(line);
        }
      }
      const active = lines.some((m) => m.state === "aktiv");
      const count = $("rr-count-models");
      if (count) { count.textContent = lines.length ? (active ? "aktiv" : "idle") : ""; count.classList.toggle("hot", active); }
      const primary = lines.find((m) => m.primary) || lines[0];
      if (primary) primaryModel = primary.name;
      const stat = $("stat-model");
      if (stat && primary) {
        stat.hidden = false;
        setText("stat-model-value", primary.name);
      }
    }

    // --- system_load: Auslastung (Vorschlag b, OE-17), alle 5 s vom Backend, nur lokal gelesen
    function onSystemLoad(data) {
      const box = $("rr-system");
      if (!box) return;
      const sec = doc.querySelector('.rr-sec[data-sec="system"]');
      if (sec) sec.hidden = false;
      clear(box);
      const items = loadStats(data);
      const stats = el("div", "rr-stats");
      for (const [k, v] of items) {
        const s = el("div", "rr-stat");
        s.append(el("span", "meta", k), el("b", null, v));
        stats.appendChild(s);
      }
      box.appendChild(stats);
      const detail = items.map((i) => i[2]).filter(Boolean).join(" · ");
      if (detail) box.appendChild(el("div", "rn-desc", detail));
      const high = items.some((i) => i[3] >= 90);
      const count = $("rr-count-system");
      if (count) { count.textContent = high ? "hoch" : "live"; count.classList.toggle("hot", high); }
    }

    function setWorkspaceMode(mode) {
      workspaceMode = mode === "split" || mode === "workspace" ? mode : "stage";
      builderActive = workspaceMode !== "stage";
      if (workspaceMode === "split") {
        clearTimeout(idleTimer);
        openChat();
      }
      renderMode();
    }

    function setBuilderActive(on) {
      setWorkspaceMode(on ? "workspace" : "stage");
    }

    renderMode();
    return { onState, onMessage, onNotice, onActivity, seedActivity, onDashboardData, onGraphState, onSystemLoad, setNoticeCount, setBuilderActive, setWorkspaceMode, setMute, setHalt,
      openChat, closeChat, fitInput, isChatOpen: () => chatOpen, stop: () => { clearInterval(clockTimer); clearTimeout(idleTimer); } };
  }

  // [Name, Anzeige, Detail oder null, Zahl oder null] — unbekannte Werte als „–“, nie geraten
  function loadStats(data) {
    const d = data || {};
    const num = (v) => (typeof v === "number" && Number.isFinite(v) ? v : null);
    const pct = (v) => (num(v) === null ? "–" : `${Math.round(v)} %`);
    const gb = (v) => (num(v) === null ? null : `${String(v).replace(".", ",")} GB`);
    const ram = gb(d.ram_used_gb) && gb(d.ram_total_gb) ? `RAM ${gb(d.ram_used_gb)} von ${gb(d.ram_total_gb)}` : null;
    const vram = gb(d.vram_used_gb) ? `Grafikspeicher ${gb(d.vram_used_gb)}` : null;
    return [["CPU", pct(d.cpu), null, num(d.cpu)], ["RAM", pct(d.ram), ram, num(d.ram)], ["GPU", pct(d.gpu), vram, num(d.gpu)]];
  }

  return { create, stateText, formatClock, splitCards, modelLines, localShare, modeText, breakpoint, loadStats };
});
