(() => {
  const WS_URL = "ws://localhost:8765";
  const stateLabel = document.getElementById("state-label");
  const connLabel = document.getElementById("conn");
  const canvas = document.getElementById("waveform");
  const transcript = document.getElementById("transcript");
  const textInput = document.getElementById("text-input");
  const sendBtn = document.getElementById("send-btn");
  const builderLink = document.getElementById("builder-link");
  const workspaceBtn = document.getElementById("workspace-btn");
  const calibrateBtn = document.getElementById("calibrate-btn");
  const banner = document.getElementById("status-banner");
  const bannerSpinner = document.getElementById("banner-spinner");
  const bannerText = document.getElementById("banner-text");
  const bannerAction = document.getElementById("banner-action");
  const loadingScreen = document.getElementById("loading-screen");
  const loadingTitle = document.getElementById("loading-title");
  const loadingText = document.getElementById("loading-text");
  const loadingSpinner = document.getElementById("loading-spinner");
  const loadingAction = document.getElementById("loading-action");

  const waveform = window.TrinityWaveform(canvas, stateLabel);
  // Dashboard-Redesign (2026-09-22): #state-label lebt jetzt in der
  // voice-pill (oben in der Stage) statt unter der (nun versteckten)
  // Waveform-Canvas — waveform.js selbst bleibt unverändert (schreibt
  // weiterhin nur IDLE/LISTENING/THINKING/SPEAKING in stateLabel.textContent).
  // applyState koppelt zusätzlich die Puls-Geschwindigkeit der voice-pill an
  // denselben echten State (Nutzer-Auftrag: "Listening"-Anzeige an
  // STT-Status koppeln).
  const voicePill = document.getElementById("voice-pill");
  function applyState(state) {
    waveform.setState(state);
    hud?.onState(state);
    core?.setState(state);
    builderCore?.setState(state);
    if (voicePill) {
      voicePill.classList.remove("state-idle", "state-listening", "state-thinking", "state-speaking");
      voicePill.classList.add(`state-${["idle", "listening", "thinking", "speaking"].includes(state) ? state : "idle"}`);
    }
  }
  const setState = applyState;

  let ws = null;

  // Anhang D.8: Kurztour — „Überspringen“ beendet sie im Backend und sofort in der Anzeige
  const tourView = window.TrinityTour?.create(document, { onSkip: () => send({ type: "tour_skip" }) });

  function send(obj) {
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify(obj));
      return true;
    }
    return false;   // Capture (5f) meldet dann „nicht gespeichert“
  }
  window.TrinityBuilder?.setSender(send);

  // Anhang D.6 (2026-11-09): Voreinstellung, Akzentfarbe, Schriftgröße und Kontrast aus settings.json, live
  // core_style (Anhang E.1, 2026-11-14) gilt für den großen und den kleinen Core im HUD. Beide entstehen weiter
  // unten; applyAppearance läuft erst asynchron (Promise, IPC), dann gibt es sie schon.
  const applyAppearance = (value) => {
    window.TrinityAppearance?.apply(document, value, "#panel");
    const coreStyle = window.TrinityAppearance?.sanitize(value).core_style;
    core?.setStyle(coreStyle);
    builderCore?.setStyle(coreStyle);
  };
  window.trinityAPI?.getAppearance?.().then(applyAppearance).catch(() => {});
  window.trinityAPI?.onAppearance?.(applyAppearance);

  // 2026-11-09 (Titanium Copper): Darstellung — Uhr, Ambient/Interaction, Chat-Zustände, Sidebars (hud-layout.js)
  const hud = window.TrinityHud?.create(document, {
    window,
    storage: (() => { try { return window.localStorage; } catch (_e) { return null; } })(),
    // Anhang E.1: Mikrofon und Stimme getrennt stumm; Sprechen bleibt über Win+J
    onMute: (channel, muted) => send({ type: "set_mute", channel, muted }),
    // Zieldatei 30.6: Knopf „Alles stoppen“ — gedrückt hält Trinity an, ein zweiter Klick hebt es auf
    onHalt: (halted) => send({ type: halted ? "stop_all" : "resume_all" }),
  });
  // Core der Stage (core.js, Partikel oder Linien): reagiert nur auf echte Signale — state, Meldungen, Vorschläge, neue Fakten
  const core = window.TrinityCore?.create(document.getElementById("core-canvas"));
  // im Builder dockt ein kleiner, ruhender Core unten links an (PDF Seite 4, Zustand C); der große pausiert dort
  const builderCore = window.TrinityCore?.create(document.getElementById("builder-core"), { static: true });

  // 2026-09-23 (Aufgabe 1-4): Seiten-Panels der linken Leiste (panels.js +
  // panel-models/-connect/-skills.js). Jede WS-Nachricht geht zusätzlich an
  // panels.handleMessage() (siehe ws.onmessage) — Panels reagieren nur auf
  // ihre eigenen Typen, die bestehende Verarbeitung unten bleibt unverändert.
  const panels = window.TrinityPanels?.create({
    send,
    api: window.trinityAPI,
    isConnected: () => Boolean(ws && ws.readyState === WebSocket.OPEN),
    appendToTranscript: (node) => {
      transcript.appendChild(node);
      transcript.scrollTop = transcript.scrollHeight;
    },
  });

  // --------------------------------------------------------------
  // Verlauf — zeigt jede Nachricht (type:'message' vom Backend), egal ob
  // sie per Mikrofon gesprochen oder hier eingetippt wurde (siehe
  // TrinityCore.process_turn() in backend/main.py — genau ein Broadcast-Pfad
  // für beides).
  // --------------------------------------------------------------
  function appendMessage(role, text) {
    const el = document.createElement("div");
    el.className = `msg ${role === "user" ? "user" : "trinity"}`;
    el.textContent = text;
    transcript.appendChild(el);
    transcript.scrollTop = transcript.scrollHeight;
    return el;
  }

  // --------------------------------------------------------------
  // Beta-Vorbereitung 1.3 — verständliche Systemmeldungen. Das Backend sendet
  // `system_notice {code, level, text, action?}` (z.B. Ollama nicht erreichbar,
  // Modell fehlt, kein Mikrofon, kein API Key) und hebt sie mit
  // `system_notice_clear {code}` wieder auf. Der Text kommt fertig formuliert aus
  // backend/services/user_messages.py. Der interne `code` bleibt unsichtbar; eine Störung bringt
  // zusätzlich `error_code` (T-…) und `fix` mit (27.7, backend/services/error_codes.py), beide als Klartext.
  // Eine Meldung pro `code`: kommt dieselbe erneut (z.B. nach Reconnect), ersetzt
  // sie die alte statt sich zu stapeln.
  // --------------------------------------------------------------
  const NOTICE_ACTIONS = {
    open_setup: { label: "Setup öffnen", run: () => window.trinityAPI?.openSetup("api_key") },
    calibrate_mic: { label: "Mikrofon kalibrieren", run: () => send({ type: "calibrate_mic" }) },
  };
  const NOTICE_CHOICE_TYPES = ["payment_decide", "budget_decide"];

  // Dashboard-Redesign (2026-09-22) — "Meldungen"-Badge im linken Rail:
  // zählt echte, gerade aktive Systemmeldungen (nicht hart kodiert wie im
  // Design-Mockup). Ein `code` kann nur einmal gleichzeitig aktiv sein
  // (siehe removeNotice-Aufruf oben in appendSystemNotice), das Set spiegelt
  // also exakt die im Transcript sichtbaren `.msg.system`-Elemente wider.
  const activeNoticeCodes = new Set();
  const meldungenBadge = document.getElementById("meldungen-badge");
  function updateMeldungenBadge() {
    if (!meldungenBadge) return;
    const count = activeNoticeCodes.size;
    meldungenBadge.textContent = String(count);
    meldungenBadge.hidden = count === 0;
    hud?.setNoticeCount(count);
  }

  function removeNotice(code) {
    [...transcript.children].forEach((el) => {
      if (el.dataset && el.dataset.notice === code) el.remove();
    });
    if (code) activeNoticeCodes.delete(code);
    updateMeldungenBadge();
  }

  function appendSystemNotice(data) {
    if (typeof data.text !== "string" || !data.text) return;
    // E.7: unter der gewählten Mindeststufe nur Activity und Meldungen-Panel (Rückfragen kommen nie leise)
    if (data.quiet && !Array.isArray(data.choices)) { hud?.onActivity(data); return; }
    const code = typeof data.code === "string" ? data.code : "";
    if (code) removeNotice(code);
    if (code) activeNoticeCodes.add(code);
    updateMeldungenBadge();
    const level = ["info", "warning", "error", "ok"].includes(data.level) ? data.level : "info";
    const el = document.createElement("div");
    el.className = `msg system ${level}`;
    if (code) el.dataset.notice = code;
    const text = document.createElement("span");
    text.className = "notice-text";
    text.textContent = data.text;
    if (typeof data.error_code === "string" && typeof data.fix === "string" && data.error_code && data.fix) {
      const fix = document.createElement("span");
      fix.className = "notice-fix";
      const errorCode = document.createElement("span");
      errorCode.className = "notice-code";
      errorCode.textContent = data.error_code;
      fix.append(errorCode, ` ${data.fix}`);
      text.appendChild(fix);
    }
    el.appendChild(text);
    const action = NOTICE_ACTIONS[data.action];
    if (action) {
      const button = document.createElement("button");
      button.className = "action-btn";
      button.type = "button";
      button.textContent = action.label;
      button.addEventListener("click", action.run);
      el.appendChild(button);
    }
    // Zieldatei 4.6 (2026-11-10): Rückfrage zu einer Zahlung oder einem Budget — nur diese Typen, nur Ja/Nein
    for (const choice of Array.isArray(data.choices) ? data.choices : []) {
      if (!NOTICE_CHOICE_TYPES.includes(choice.type) || typeof choice.id !== "string") continue;
      const button = document.createElement("button");
      button.className = "action-btn";
      button.type = "button";
      button.textContent = choice.approve === true ? "Ja" : "Nein";
      button.addEventListener("click", () => {
        el.querySelectorAll("button").forEach((b) => { b.disabled = true; });
        send({ type: choice.type, id: choice.id, approve: choice.approve === true });
        if (code) inbox?.remove(`notice:${code}`); // entschieden: das Backend hebt die Rückfrage nicht eigens auf
      });
      el.appendChild(button);
    }
    transcript.appendChild(el);
    transcript.scrollTop = transcript.scrollHeight;
    hud?.onNotice(data);
    if (level === "ok") core?.pulse("service"); // z.B. „Ollama ist wieder erreichbar“: ein Paket wandert zum Zentrum
  }

  // --------------------------------------------------------------
  // Beta-Vorbereitung 2.1 — einmalige Begrüßung nach dem Setup. Das Backend
  // schickt `onboarding {greeting, capabilities[{id,label,active,detail}],
  // closing}` genau ein Mal (Flag onboarding.completed) und spricht den
  // Begrüßungssatz selbst. Gebaut wird in onboarding-view.js (ohne innerHTML).
  // Kommt sie doch ein zweites Mal (Backend-Neustart mitten in der Begrüßung),
  // ersetzt die neue die alte statt sich zu stapeln.
  // --------------------------------------------------------------
  function appendOnboarding(data) {
    const bubble = window.TrinityOnboarding?.build(document, data);
    if (!bubble) return;
    transcript.querySelectorAll(".msg.onboarding").forEach((old) => old.remove());
    transcript.appendChild(bubble);
    transcript.scrollTop = transcript.scrollHeight;
    hud?.openChat();
  }

  // Beta 2.2 — "Mikrofon kalibrieren": das Backend misst 5 Sekunden lang die
  // Umgebungsgeräusche und stellt die Empfindlichkeit selbst ein (Ergebnis kommt
  // als system_notice in den Chat). Der Knopf ist währenddessen gesperrt, damit
  // nicht zwei Messungen gleichzeitig laufen.
  const CALIBRATION_LOCK_MS = 7000;
  calibrateBtn.addEventListener("click", () => {
    if (!ws || ws.readyState !== WebSocket.OPEN) return; // Verbindungsbanner erklärt, warum nichts passiert
    send({ type: "calibrate_mic" });
    const label = calibrateBtn.textContent;
    calibrateBtn.disabled = true;
    calibrateBtn.textContent = "MESSE…";
    setTimeout(() => {
      calibrateBtn.disabled = false;
      calibrateBtn.textContent = label;
    }, CALIBRATION_LOCK_MS);
  });

  // Block A1 — Token-Streaming (`llm.streaming_enabled`, siehe backend/
  // main.py `_make_stream_broadcaster`). WS-Contract `stream_chunk:
  // {stream_id, text, done}` — `text` ist bei done=false ein Delta, bei
  // done=true nur ein Ende-Signal (leer). Eine Trinity-Bubble wird beim
  // ersten Chunk einer stream_id angelegt und live befüllt; die
  // anschließende, abschließende `message`-Nachricht (trägt dieselbe
  // stream_id) überschreibt den Text noch einmal autoritativ (Absicherung
  // gegen verlorene Chunks) statt eine zweite Bubble anzulegen — siehe
  // handleMessage() unten. Läuft Streaming aus (kein `stream_id` je
  // gesehen), verhält sich alles exakt wie vorher.
  const activeStreams = new Map(); // stream_id -> Bubble-Element

  function handleStreamChunk(data) {
    let el = activeStreams.get(data.stream_id);
    // B8 (2026-09-26): ein Modell scheiterte mitten im Stream, das nächste fängt neu an.
    if (data.reset) {
      if (el) el.textContent = "";
      return;
    }
    if (!el) {
      el = appendMessage("trinity", "");
      activeStreams.set(data.stream_id, el);
    }
    if (data.text) {
      el.textContent += data.text;
      transcript.scrollTop = transcript.scrollHeight;
    }
    // done:true räumt hier bewusst NICHT aus activeStreams auf — die
    // anschließende, abschließende 'message'-Nachricht (siehe handleMessage)
    // erledigt das, damit ein zwischen 'done' und 'message' eintreffender
    // (theoretisch möglicher, verspäteter) Chunk noch dieselbe Bubble trifft
    // statt eine neue Bubble ohne Vorgeschichte anzulegen.
  }

  // Langzeit-Ziel "Bild-Generierung" — eigener Broadcast-Typ `image` statt
  // den Data-URL-String in den Text zu quetschen (siehe backend/main.py
  // process_turn()). Bild-Element per createElement + Attribut-Zuweisung
  // (nie innerHTML mit dynamischem Inhalt, gleiche Disziplin wie
  // appendMessage/renderQuickAccess in shell.js). `src` wird vor dem
  // Zuweisen validiert (nur `data:image/...;base64,` erlaubt) — Regel:
  // Backend-Daten sind kein Angreifer-Modell hier, aber defensiv trotzdem
  // kein roher, ungeprüfter String in ein Attribut.
  function appendImageMessage(dataUrl, prompt) {
    const wrap = document.createElement("div");
    wrap.className = "msg trinity";
    if (prompt) {
      const caption = document.createElement("div");
      caption.className = "img-caption";
      caption.textContent = prompt;
      wrap.appendChild(caption);
    }
    if (typeof dataUrl === "string" && /^data:image\/(png|jpeg|webp);base64,/.test(dataUrl)) {
      const img = document.createElement("img");
      img.className = "generated-image";
      img.src = dataUrl;
      img.alt = prompt || "Generiertes Bild";
      wrap.appendChild(img);
    }
    transcript.appendChild(wrap);
    transcript.scrollTop = transcript.scrollHeight;
    hud?.openChat();
  }

  // Beta 3.2/3.3 — kleine Zeile unter Trinitys Antwort: "qwen2.5:14b · lokal · ~240 Tokens".
  // Das Backend schickt die Felder nur, wenn ui.show_model_label/ui.show_token_count an sind.
  function renderAnswerMeta(bubble, data) {
    bubble.querySelectorAll(".msg-meta").forEach((old) => old.remove());
    const meta = window.TrinityAnswerMeta?.format(data);
    if (!meta) return;
    const line = document.createElement("div");
    line.className = "msg-meta";
    line.textContent = meta.text;
    if (meta.title) line.title = meta.title;
    bubble.appendChild(line);
  }

  // 2026-09-25 (Fugu) — Daumen hoch/runter unter Antworten, die eine turn_id tragen (Backend
  // schickt sie nur mit ui.feedback_buttons). Das Feedback (WS `feedback`) ist die
  // stärkste Lernquelle des gelernten Routers; ein zweiter Klick ändert die Wertung.
  function renderFeedback(bubble, data) {
    bubble.querySelectorAll(".msg-feedback").forEach((old) => old.remove());
    if (typeof data.turn_id !== "string" || !/^[a-z0-9]{6,32}$/i.test(data.turn_id)) return;
    if (!data.feedback) return;   // 5c: die turn_id kann auch nur der Grundlage gehören
    const wrap = document.createElement("div");
    wrap.className = "msg-feedback";
    // Produktreife Schritt 3: Phosphor-Daumen statt Emoji, der Name steht in title/aria-label
    for (const [rating, icon, title] of [["up", "thumbs-up", "Gute Antwort"], ["down", "thumbs-down", "Schlechte Antwort"]]) {
      const button = document.createElement("button");
      button.type = "button";
      const svg = window.TrinityIcons?.svg(document, icon, { size: 14 });
      if (svg) button.appendChild(svg);
      else button.textContent = title;
      button.title = title;
      button.setAttribute("aria-label", title);
      button.setAttribute("aria-pressed", "false");
      button.addEventListener("click", () => {
        send({ type: "feedback", turn_id: data.turn_id, rating });
        wrap.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b === button)));
        wrap.classList.add("rated");
      });
      wrap.appendChild(button);
    }
    bubble.appendChild(wrap);
  }

  // Produktreife 5c (Zieldatei 46.5, PROTOTYP) — Knopf „Grundlage“ unter Antworten mit `basis` (ui.answer_provenance),
  // nur in der neuen Navigation. Ein Klick holt provenance_get, die Ansicht erscheint unter genau dieser Antwort.
  const basisBubbles = new Map();
  function renderBasis(bubble, data) {
    bubble.querySelectorAll(".msg-basis-btn, .msg-basis").forEach((old) => old.remove());
    if (!data.basis || typeof data.turn_id !== "string" || !/^[a-z0-9]{6,32}$/i.test(data.turn_id)) return;
    if (!document.getElementById("panel")?.classList.contains("nav-v2")) return;
    const button = document.createElement("button");
    button.type = "button";
    button.className = "msg-basis-btn";
    button.textContent = "Grundlage";
    button.setAttribute("aria-expanded", "false");
    button.addEventListener("click", () => {
      const open = bubble.querySelector(".msg-basis");
      if (open) {
        open.remove();
        button.setAttribute("aria-expanded", "false");
        return;
      }
      basisBubbles.set(data.turn_id, bubble);
      send({ type: "provenance_get", turn_id: data.turn_id });
    });
    bubble.appendChild(button);
  }

  function showBasis(data) {
    const bubble = basisBubbles.get(data.turn_id);
    if (!bubble) return;
    basisBubbles.delete(data.turn_id);
    bubble.querySelectorAll(".msg-basis").forEach((old) => old.remove());
    const view = window.TrinityAnswerBasis?.render(document, data);
    if (view) bubble.appendChild(view);
    bubble.querySelector(".msg-basis-btn")?.setAttribute("aria-expanded", "true");
  }

  // --------------------------------------------------------------
  // 2026-10-31 (Presence Layer + Worker Layer) — Aufgaben-Leiste unter der Waveform: `task_update` vom Backend
  // (alle 2 s, solange etwas läuft), Klick auf eine Zeile öffnet die Details mit Abbrechen/Pause/Weiter (WS
  // task_cancel / task_pause / task_resume). Rendering in task-bar.js.
  // --------------------------------------------------------------
  const taskBar = document.getElementById("task-bar");
  const taskDetails = document.getElementById("task-details");
  let currentTasks = [];
  let openTaskId = null;
  const taskHandlers = {
    onOpen: (taskId) => {
      openTaskId = taskId;
      renderTaskDetails();
    },
    onClose: () => {
      openTaskId = null;
      if (taskDetails) taskDetails.hidden = true;
    },
    onCancel: (taskId) => send({ type: "task_cancel", task_id: taskId }),
    onPause: (taskId) => send({ type: "task_pause", task_id: taskId }),
    onResume: (taskId) => send({ type: "task_resume", task_id: taskId }),
    // Zieldatei 27.4: fehlgeschlagene Aufgabe neu starten, Frage einer wartenden Aufgabe beantworten
    onRetry: (taskId) => send({ type: "task_retry", task_id: taskId }),
    onAnswer: (taskId, text) => send({ type: "task_answer", task_id: taskId, text }),
  };

  function renderTaskDetails() {
    if (!taskDetails || !openTaskId) return;
    const task = currentTasks.find((t) => t.task_id === openTaskId);
    if (!task) {
      taskHandlers.onClose();
      return;
    }
    window.TrinityTaskBar?.renderDetails(taskDetails, task, taskHandlers);
  }

  function renderTasks(tasks) {
    currentTasks = Array.isArray(tasks) ? tasks : [];
    window.TrinityTaskBar?.render(taskBar, currentTasks, taskHandlers);
    renderTaskDetails();
  }

  function handleMessage(data) {
    hud?.onMessage(data);
    if (data.role === "trinity" && data.stream_id && activeStreams.has(data.stream_id)) {
      const el = activeStreams.get(data.stream_id);
      el.textContent = data.text; // autoritative Endfassung, ersetzt evtl. verlorene/doppelte Deltas
      renderAnswerMeta(el, data);
      renderFeedback(el, data);
      renderBasis(el, data);
      activeStreams.delete(data.stream_id);
      transcript.scrollTop = transcript.scrollHeight;
      return;
    }
    const bubble = appendMessage(data.role, data.text);
    if (data.role === "trinity") {
      renderAnswerMeta(bubble, data);
      renderFeedback(bubble, data);
      renderBasis(bubble, data);
    }
  }

  // --------------------------------------------------------------
  // 2026-10-27 (Nutzer-Auftrag) — Dateien im Chat: Büroklammer-Knopf, Drag & Drop aufs Fenster,
  // Einfügen (Strg+V). Der Inhalt geht als Base64 mit der Nachricht (`attachments`), das
  // Backend liest ihn (backend/services/attachments.py) und hält die Datei ein paar Züge im
  // Gespräch — solange zeigt die Leiste sie als "im Gespräch" mit ✕ (WS `attachments`).
  // --------------------------------------------------------------
  const Attach = window.TrinityAttachments;
  const attachBtn = document.getElementById("attach-btn");
  const attachInput = document.getElementById("attach-input");
  const attachBar = document.getElementById("attach-bar");
  const chatBar = document.querySelector(".chat-bar");
  let pendingFiles = []; // angehängt, noch nicht gesendet
  let activeFiles = []; // laut Backend noch im Gespräch

  function makeChip(label, removeLabel, onRemove, active) {
    const chip = document.createElement("div");
    chip.className = active ? "attach-chip active" : "attach-chip";
    const name = document.createElement("span");
    name.textContent = label;
    name.title = label;
    const remove = document.createElement("button");
    remove.type = "button";
    remove.textContent = "✕";
    remove.title = removeLabel;
    remove.setAttribute("aria-label", removeLabel);
    remove.addEventListener("click", onRemove);
    const clip = window.TrinityIcons?.svg(document, "paperclip", { size: 14 }); // statt des früheren Emoji im Text
    chip.append(...[clip, name, remove].filter(Boolean));
    return chip;
  }

  function renderAttachBar() {
    if (!attachBar || !Attach) return;
    while (attachBar.firstChild) attachBar.removeChild(attachBar.firstChild);
    pendingFiles.forEach((file, index) => {
      attachBar.appendChild(makeChip(Attach.chipLabel(file.name, file.size), "Datei entfernen", () => {
        pendingFiles.splice(index, 1);
        renderAttachBar();
      }, false));
    });
    if (!pendingFiles.length) {
      activeFiles.forEach((item) => {
        const label = `${Attach.chipLabel(item.name, item.size)} · im Gespräch`;
        attachBar.appendChild(makeChip(label, "Datei aus dem Gespräch nehmen", () => send({ type: "attachments_clear" }), true));
      });
    }
    attachBar.hidden = attachBar.childElementCount === 0;
    hud?.fitInput();
  }

  function addFiles(fileList) {
    if (!Attach) return;
    const { accepted, rejected } = Attach.checkFiles(pendingFiles, Array.from(fileList || []));
    pendingFiles = pendingFiles.concat(accepted);
    rejected.forEach((item) => appendMessage("trinity", `${item.name}: ${item.reason}`));
    renderAttachBar();
    textInput.focus();
  }

  attachBtn?.addEventListener("click", () => attachInput?.click());
  attachInput?.addEventListener("change", () => {
    addFiles(attachInput.files);
    attachInput.value = "";
  });
  // Ohne preventDefault navigiert Electron zur abgelegten Datei — das HUD wäre weg.
  window.addEventListener("dragover", (e) => {
    if (!Attach?.hasFiles(e.dataTransfer)) return;
    e.preventDefault();
    chatBar?.classList.add("drag-over");
  });
  window.addEventListener("dragleave", (e) => {
    if (e.relatedTarget === null) chatBar?.classList.remove("drag-over");
  });
  window.addEventListener("drop", (e) => {
    if (!Attach?.hasFiles(e.dataTransfer)) return;
    e.preventDefault();
    chatBar?.classList.remove("drag-over");
    addFiles(e.dataTransfer.files);
  });
  textInput.addEventListener("paste", (e) => {
    const files = e.clipboardData?.files;
    if (files && files.length) {
      e.preventDefault();
      addFiles(files);
    }
  });

  async function sendText() {
    const text = textInput.value.trim();
    if (!pendingFiles.length) {
      if (!text) return;
      send({ type: "text", text });
      textInput.value = "";
      hud?.fitInput();
      return;
    }
    if (!ws || ws.readyState !== WebSocket.OPEN) {
      appendMessage("trinity", "Keine Verbindung zum Backend — die Datei bleibt angehängt.");
      return;
    }
    const files = pendingFiles;
    pendingFiles = [];
    textInput.value = "";
    renderAttachBar();
    try {
      const attachments = await Promise.all(
        files.map(async (file) => Attach.payloadFor(file.name, file.size, Attach.toBase64(await file.arrayBuffer()))),
      );
      send({ type: "text", text, attachments });
    } catch (err) {
      appendMessage("trinity", "Die Datei ließ sich nicht lesen.");
    }
  }
  sendBtn.addEventListener("click", sendText);
  // Inbox (HUD Nocturne, Schritt H4): sammelt Offenes aus den WS-Nachrichten; Öffnen führt an den Ort der Entscheidung.
  function openInboxItem(open) {
    if (open.notice) {
      const bubble = [...transcript.children].find((el) => el.dataset && el.dataset.notice === open.notice);
      bubble?.scrollIntoView({ block: "center" });
      bubble?.querySelector("button:not(:disabled)")?.focus();
    } else if (open.panel) {
      panels?.openPanel(open.panel, { focus: true });
    } else if (open.task) {
      taskHandlers.onOpen(open.task);
    } else if (open.sec) {
      const sec = document.querySelector(`.rr-sec[data-sec="${open.sec}"]`);
      sec?.classList.remove("collapsed");
      sec?.scrollIntoView({ block: "nearest" });
    }
  }
  const inbox = window.TrinityInbox?.create(document.getElementById("rr-inbox"), {
    // zweiter Zähler: Inbox-Knopf der Topbar (navigation_v2, Produktreife Schritt 2)
    countEl: [document.getElementById("rr-count-inbox"), document.getElementById("tb-count-inbox")], onOpen: openInboxItem,
  });
  // Kontext-Leiste (HUD Nocturne H3, echt seit Vorschlag c): Klick -> context_set, das Backend bestätigt mit
  // context_info. Startet Personal, Work sperrt die Eingabe (Gespräche nur im Personal-Kontext).
  const contextBar = window.TrinityContext?.create({
    bar: document.getElementById("ctx-bar"), panel: document.getElementById("panel"),
    band: document.getElementById("ctx-band"), input: textInput, sendBtn,
    areaSelect: document.getElementById("ctx-area"),   // Zieldatei 37: Lebensbereich, gilt erst nach context_info
    onChange: (ctx) => inbox?.setContext(ctx),
    onSwitch: (ctx) => send({ type: "context_set", context: ctx }),
    onArea: (area) => send({ type: "area_set", area }),
  });
  // Befehlspalette (HUD Nocturne, Schritt H5): Strg+K. Bereiche und Panels = Knöpfe der linken Leiste, dazu Aktionen.
  function showInbox() {
    const hud = document.getElementById("panel");
    if (hud?.classList.contains("side-r-compact") && !hud.classList.contains("rr-open")) document.getElementById("rr-toggle")?.click();
    openInboxItem({ sec: "inbox" });
  }
  // im Build ist die Gesprächsansicht ausgeblendet (nicht fokussierbar): erst zurück auf Stage
  function focusInput() {
    if (document.getElementById("panel").classList.contains("builder-active")) document.getElementById("mode-core-btn")?.click();
    textInput.focus();
  }
  // Produktreife 5b: Treffer der Suche öffnen ihr Panel; Dokumente zusätzlich das Original (wie „Original öffnen“)
  function openSearchHit(target) {
    if (target?.panel) panels?.openPanel(target.panel, { focus: true });
    if (target?.action === "knowledge_open") send({ type: "knowledge_open", id: target.id });
  }
  const palette = window.TrinityPalette?.create({
    dialog: document.getElementById("cmdk"), input: document.getElementById("cmdk-input"),
    list: document.getElementById("cmdk-list"), opener: document.getElementById("cmdk-btn"),
    // Suche über die Quellen (Zieldatei 46.3, 53.5, PROTOTYP): nur mit navigation_v2, die Palette fragt über send
    search: {
      enabled: () => document.getElementById("panel").classList.contains("nav-v2"),
      kind: document.getElementById("cmdk-kind"), range: document.getElementById("cmdk-range"),
      source: document.getElementById("cmdk-source"), status: document.getElementById("cmdk-status"),
      query: (payload) => send({ type: "search_query", ...payload }),
      open: openSearchHit,
    },
    entries: () => [
      ...window.TrinityPalette.railEntries(document.getElementById("rail-left")),
      { group: "Aktionen", kind: "Aktion", label: "Kontext wechseln (Personal / Work)", keywords: "privat arbeit", run: () => contextBar?.toggle() },
      { group: "Aktionen", kind: "Aktion", label: "Eingabe fokussieren", keywords: "chat schreiben nachricht", run: focusInput },
      { group: "Aktionen", kind: "Aktion", label: "Inbox zeigen", keywords: "offen freigabe frage", run: showInbox },
      // 53.4: Ansichten Normal (= Stage), Fokus, Kompakt, Build, Monitoring
      ...(window.TrinityNavV2?.VIEWS || []).map((view) => ({
        group: "Aktionen", kind: "Aktion", label: `Ansicht: ${view}`, keywords: `ansicht layout ${window.TrinityNavV2.VIEW_KEYWORDS[view]}`,
        run: () => window.TrinityNavV2.setView(document, view, { openPanel: (id) => panels?.openPanel(id, { focus: true }), focusInput }),
      })),
    ],
  });
  // Produktreife 5f (Zieldatei 46.2, PROTOTYP): Global Capture nur mit capture.enabled; „Frage“ landet nur in der Eingabe
  const captureBtn = document.getElementById("tb-capture");
  const capture = window.TrinityCapture?.create({
    dialog: document.getElementById("capture"), input: document.getElementById("capture-input"),
    kind: document.getElementById("capture-kind"), target: document.getElementById("capture-target"),
    status: document.getElementById("capture-status"), save: document.getElementById("capture-save"),
    cancel: document.getElementById("capture-cancel"),
  }, {
    send,
    toChat: (text) => { textInput.value = text; hud?.fitInput(); focusInput(); },
    notify: (text) => appendSystemNotice({ text, level: "ok" }),
  });
  window.trinityAPI?.getCaptureState?.().then((state) => {
    if (!capture || !state?.enabled) return;
    capture.setShortcut(state);
    captureBtn.disabled = false;
    captureBtn.title = state.active ? `Capture (${state.shortcut})` : `Capture — ${state.error}`;
    captureBtn.addEventListener("click", () => capture.open());
    window.trinityAPI.onCaptureOpen?.(() => capture.open());
  }).catch(() => {});
  // Produktreife Schritt 2 (Zieldatei 53, PROTOTYP): Navigation nach acht Bereichen mit ui.navigation_v2 (Standard an seit 2026-11-25)
  window.trinityAPI?.getUiFlags?.().then((flags) => {
    if (flags?.navigation_v2) window.TrinityNavV2?.apply(document, { onChat: focusInput, onInbox: showInbox });
  }).catch(() => {});
  // Enter sendet, Shift+Enter macht eine neue Zeile (die Eingabe ist ein mitwachsendes Textfeld)
  textInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      sendText();
    }
  });

  // Workspace (Zieldatei Anhang E.6, 2026-11-14): Modul-Reiter im Build-Mode, siehe workspace-view.js.
  // Steht vor openBuilderMode, weil beide Funktionen ihn benutzen.
  const workspace = window.TrinityWorkspace?.create({
    send,
    tabs: document.getElementById("ws-bar"),
    modules: document.getElementById("ws-modules"),
    layout: document.getElementById("builder-layout"),
    banner: document.getElementById("ws-banner"),
    bannerText: document.getElementById("ws-banner-text"),
    back: document.getElementById("ws-banner-back"),
    openBuilder: () => openBuilderMode(),
    closeBuilder: () => closeBuilderMode(),
    isBuilderOpen: () => !!window.TrinityBuilder?.isOpen(),
    onSelect: (id) => { if (id === "builder") setTimeout(() => builderCore?.redraw(), 60); },
  });

  // --------------------------------------------------------------
  // Builder-Modus (Zieldatei Block 8, KERN) — zweiter Modus in DIESEM
  // Fenster (siehe builder-view.js + index.html #builder-view), kein
  // eigenes BrowserWindow mehr. openBuilderMode()/closeBuilderMode() sind
  // die einzigen beiden Stellen, die den Wechsel tatsächlich auslösen —
  // Win+B, die Core/Build-Tabs der Top-Bar und der Sprach-/Chat-Intent
  // laufen alle hier zusammen (das frühere ✕ im Builder entfiel mit dem
  // Build-Redesign 2026-09-23).
  // --------------------------------------------------------------
  function openBuilderMode() {
    if (window.TrinityBuilder?.isOpen()) return;
    window.trinityAPI?.resizeForBuilder();
    window.TrinityBuilder?.show();
    hud?.setBuilderActive(true);
    core?.setPaused(true);
    setTimeout(() => builderCore?.redraw(), 60); // erst sichtbar hat die Canvas ihre Größe
    workspaceBtn?.setAttribute("aria-pressed", "true");
    workspace?.opened(); // Inhalt, der bei geschlossenem Build-Mode kam, erst jetzt mit Größe rendern
    send({ type: "builder_mode", active: true });
  }

  function closeBuilderMode() {
    if (!window.TrinityBuilder?.isOpen()) return;
    window.TrinityBuilder?.hide();
    hud?.setBuilderActive(false);
    core?.setPaused(false);
    window.trinityAPI?.resizeForChat();
    workspaceBtn?.setAttribute("aria-pressed", "false");
    workspace?.dismiss();
    send({ type: "builder_mode", active: false });
  }

  builderLink.addEventListener("click", openBuilderMode);
  // Anhang E.1: der Rail-Eintrag „Workspace“ schaltet den Build-Mode um (derselbe Pfad wie der Build-Tab)
  workspaceBtn?.addEventListener("click", () => (window.TrinityBuilder?.isOpen() ? closeBuilderMode() : openBuilderMode()));
  // Dashboard-Redesign (2026-09-22): der "Core"-Tab im neuen Umschalter ist
  // das Gegenstück zum "Build"-Tab (= #builder-link, s.o.) — beide laufen
  // über dieselben zwei Funktionen wie Win+B/Sprache, damit alle
  // Auslöser exakt denselben Pfad nehmen (siehe openBuilderMode-Kommentar).
  document.getElementById("mode-core-btn")?.addEventListener("click", closeBuilderMode);

  // --------------------------------------------------------------
  // Dashboard-Redesign (2026-09-22; Sternensystem seit 2026-11-09 durch den Linien-Core ersetzt) —
  // "Relevant Now"-Karten aus echten Backend-Daten (WS `dashboard_data`,
  // siehe backend/main.py _send_dashboard_data()). Kommt einmal beim
  // Verbinden (hud_ready) und auf Anfrage (aktuell ungenutzt, aber der
  // WS-Typ existiert bereits für ein späteres periodisches Neuladen).
  // --------------------------------------------------------------
  const rnList = document.getElementById("rn-list");
  function renderRelevantNow(cards) {
    if (!rnList) return;
    while (rnList.firstChild) rnList.removeChild(rnList.firstChild); // nie innerHTML, siehe app.js-weite Disziplin
    if (!Array.isArray(cards) || cards.length === 0) {
      const empty = document.createElement("div");
      empty.className = "rn-empty";
      empty.textContent = "Noch nichts Neues.";
      rnList.appendChild(empty);
      return;
    }
    for (const card of cards) {
      const article = document.createElement("article");
      article.className = "rn-card";

      const meta = document.createElement("div");
      meta.className = "rn-meta";
      const tag = document.createElement("span");
      tag.className = "rn-tag";
      tag.textContent = card.tag || "";
      meta.appendChild(tag);
      if (card.time) {
        const time = document.createElement("span");
        time.className = "rn-time";
        time.textContent = card.time;
        meta.appendChild(time);
      }
      article.appendChild(meta);

      const title = document.createElement("h3");
      title.className = "rn-title";
      title.textContent = card.title || "";
      article.appendChild(title);

      const desc = document.createElement("p");
      desc.className = "rn-desc";
      desc.textContent = card.desc || "";
      article.appendChild(desc);

      rnList.appendChild(article);
    }
  }

  let lastMemoryCard = null;
  function renderDashboardData(data) {
    renderRelevantNow(hud ? hud.onDashboardData(data) : data.relevant_now);
    const cards = Array.isArray(data.relevant_now) ? data.relevant_now : [];
    // Core: gestrichelter Knoten, solange ein Vorschlag der Selbstentwicklung wartet; Welle bei einem neuen Fakt
    core?.setProposal(cards.some((c) => c && c.tag === "Self-Dev" && c.title === "Vorschlag wartet"));
    const memory = cards.find((c) => c && c.tag === "Memory");
    const memoryKey = memory ? `${memory.title}|${memory.desc}` : null;
    if (memoryKey && lastMemoryCard !== null && memoryKey !== lastMemoryCard) core?.pulse("memory");
    lastMemoryCard = memoryKey;
  }

  // Cleanup 2026-09-12 (STATUS.md Phase 8 "Offen"): Button blieb bisher
  // sichtbar auch wenn builder.enabled=false in settings.json steht — die
  // eigentliche Durchsetzung (Win+B/resize-for-builder) war schon immer
  // serverseitig in main.js abgesichert, hier geht es nur um die Sichtbar-
  // keit selbst. Regel 4/10: kein Absturz falls die IPC-Bridge fehlt/älter
  // ist — Button bleibt dann einfach sichtbar wie bisher.
  window.trinityAPI
    ?.isBuilderEnabled()
    .then((enabled) => {
      if (!enabled) builderLink.hidden = true;
      if (!enabled && workspaceBtn) workspaceBtn.hidden = true;
    })
    .catch(() => {});

  // Beta-Vorbereitung 1.3 — statt eines rohen Verbindungsstatus zeigt ein
  // Banner, was los ist und was der Nutzer tun kann
  // (Zeitlogik: connection-state.js). Nach dem Neustart-Klick übernimmt main.js
  // das Beenden/Starten der Backend-Prozesse (IPC "restart-backend").
  const connection = window.TrinityConnection.create();
  const MESSAGES = window.TrinityConnection.MESSAGES;
  const canRestart = typeof window.trinityAPI?.restartBackend === "function";

  // Beta 3.1 — Ladebildschirm: Orb im Ruhezustand + "Trinity startet...", bis die Verbindung zum Backend
  // zum ersten Mal steht. Danach nie wieder (spätere Aussetzer zeigen weiter das Banner über dem Chat, den
  // man dabei weiter sieht). Bleibt die Verbindung aus, ersetzt der Timeout-Text samt Neustart-Knopf den
  // Titel — der Ladebildschirm darf den Weg zum Neustart nie verdecken.
  const loadingOrb = window.TrinityCore ? window.TrinityCore.create(document.getElementById("loading-orb")) : null;
  let everConnected = false;
  let loadingGone = false;

  function showLoadingScreen(status, text) {
    loadingScreen.hidden = false;
    loadingScreen.classList.remove("done");
    loadingScreen.classList.toggle("timeout", status === "timeout");
    loadingTitle.hidden = status === "timeout";
    loadingSpinner.hidden = status === "timeout";
    loadingText.textContent = text;
    loadingAction.hidden = !(status === "timeout" && canRestart);
  }

  function hideLoadingScreen() {
    if (loadingGone) return;
    loadingGone = true;
    loadingScreen.classList.add("done");
    setTimeout(() => {
      loadingScreen.hidden = true;
      loadingOrb?.stop?.(); // der Orb braucht ab jetzt keine Rechenzeit mehr
    }, 450);
  }

  function renderConnection(extraText) {
    const status = connection.evaluate();
    connLabel.textContent = status === "ok" ? "VERBUNDEN" : "VERBINDE…";
    connLabel.className = status === "ok" ? "connected" : "disconnected";
    if (status === "ok") {
      everConnected = true;
      banner.hidden = true;
      hideLoadingScreen();
      return;
    }
    if (!everConnected && !loadingGone) {
      banner.hidden = true; // der Ladebildschirm sagt dasselbe, nur größer
      showLoadingScreen(status, extraText || MESSAGES[status]);
      return;
    }
    banner.hidden = false;
    banner.className = status === "timeout" ? "timeout" : "";
    bannerSpinner.hidden = status === "timeout";
    bannerText.textContent = extraText || MESSAGES[status];
    bannerAction.hidden = !(status === "timeout" && canRestart);
  }

  // Der Neustart-Knopf existiert zweimal (Banner nach dem ersten Start, Ladebildschirm davor) — beide tun dasselbe.
  async function requestBackendRestart() {
    bannerAction.disabled = true;
    loadingAction.disabled = true;
    connection.startRestart();
    renderConnection();
    let result = null;
    try {
      result = await window.trinityAPI.restartBackend();
    } catch (err) {
      result = null;
    }
    bannerAction.disabled = false;
    loadingAction.disabled = false;
    if (!result || !result.ok) {
      connection.cancelRestart(); // Neustart gescheitert -> Timeout-Zustand samt Button, erneut versuchbar
      renderConnection(MESSAGES.restartFailed);
    }
  }
  bannerAction.addEventListener("click", requestBackendRestart);
  loadingAction.addEventListener("click", requestBackendRestart);

  setInterval(renderConnection, 1000);

  // B7 (2026-09-26): Token des Backends an die Adresse hängen (backend/main.py make_ws_token_check).
  // Marketplace 3b: client=hud — kritische Aktionen nimmt das Backend nur vom HUD an (Selbstauskunft, ADR 0006).
  async function wsUrl() {
    try {
      const token = await window.trinityAPI?.getWsToken?.();
      return token ? `${WS_URL}/?token=${encodeURIComponent(token)}&client=hud` : `${WS_URL}/?client=hud`;
    } catch (_err) {
      return `${WS_URL}/?client=hud`;
    }
  }

  async function connect() {
    ws = new WebSocket(await wsUrl());

    ws.onopen = () => {
      connection.onOpen();
      renderConnection();
      // Beta 1.3: das Backend liefert noch aktive Systemmeldungen nach
      // (Ollama down, Modell fehlt, ...), falls das HUD später als sie kam.
      send({ type: "hud_ready" });
      send({ type: "workspace_ready" }); // E.6: eigene Projektionen (ohne Fremdinhalt) auch im Workspace
      send({ type: "context_get" }); // Vorschlag c: Kontext des Backends (nach Neustart wieder Personal)
      send({ type: "workflows_get" }); // offene Workflows für die Inbox
      panels?.onConnected(); // offenes Panel holt nach (Wieder-)Verbinden frische Daten
    };

    ws.onclose = () => {
      connection.onClose();
      renderConnection();
      setTimeout(connect, 2000);
    };

    ws.onerror = () => {
      // onclose folgt automatisch, kein zusaetzliches Handling noetig
    };

    ws.onmessage = (event) => {
      let data;
      try {
        data = JSON.parse(event.data);
      } catch (e) {
        return;
      }
      connection.onMessage();
      panels?.handleMessage(data);
      inbox?.onMessage(data);
      // navigation_v2 baut die Leiste beim Start um; umgeschaltet wird über einen Neustart des HUD
      if (data.type === "settings_saved" && data.ok && data.key === "ui.navigation_v2") location.reload();
      if (data.type === "context_info") contextBar?.apply(data.context);
      if (data.type === "context_info") palette?.setContext(data.context);
      capture?.onMessage(data);   // 5f: Kontext fürs Ziel, Bestätigung capture_saved
      if (data.type === "search_results") palette?.setRemote(data);
      if (data.type === "provenance_info") showBasis(data);
      if (data.type === "context_info") contextBar?.showAreas(data);
      if (data.type === "area_error") {   // abgelehnt: Auswahl springt zurück, der Grund steht im Verlauf
        contextBar?.showAreas();
        if (!panels?.isOpen("memory")) appendSystemNotice({ text: data.text, level: "warning" });
      }
      if (data.type === "state") {
        setState(data.state);
      } else if (data.type === "message") {
        handleMessage(data);
      } else if (data.type === "stream_chunk") {
        handleStreamChunk(data);
      } else if (data.type === "tts_done") {
        // Der naechste 'state'-Broadcast (listening/idle) uebernimmt die Anzeige
      } else if (data.type === "mute_state") {
        hud?.setMute(data);
      } else if (data.type === "halt_state") {
        hud?.setHalt(data);
      } else if (data.type === "open_builder") {
        // Zieldatei Block 8 "öffne Builder" (Sprache/Chat) erkannt.
        openBuilderMode();
      } else if (data.type === "close_builder") {
        // Zieldatei Block 8 "schließe Builder" (Sprache/Chat) erkannt.
        closeBuilderMode();
      } else if (data.type === "builder_saved") {
        // Build-Toolbar: Bestätigung für "Gespeichert vor X Min" (main.py save_node_position)
        window.TrinityBuilder?.handleSaved(data);
      } else if (data.type === "graph_state") {
        window.TrinityBuilder?.handleGraphState(data);
        hud?.onGraphState(data);
      } else if (data.type === "system_load") {
        hud?.onSystemLoad(data);
      } else if (data.type === "image") {
        appendImageMessage(data.data_url, data.prompt);
      } else if (data.type === "system_notice") {
        appendSystemNotice(data);
      } else if (data.type === "system_notice_clear") {
        removeNotice(data.code);
      } else if (data.type === "notice_logged") {
        hud?.onActivity(data.entry);         // E.7: Aufgabe fertig, Ziel-Vorschlag — aus dem gemeinsamen Verlauf
      } else if (data.type === "activity_history") {
        hud?.seedActivity(data.items);
      } else if (data.type === "onboarding") {
        appendOnboarding(data);
      } else if (data.type === "tour_step") {
        tourView?.step(data);
      } else if (data.type === "tour_end") {
        tourView?.end();
      } else if (data.type === "dashboard_data") {
        renderDashboardData(data);
      } else if (data.type === "attachments") {
        activeFiles = Array.isArray(data.items) ? data.items : [];
        renderAttachBar();
      } else if (data.type === "task_update") {
        renderTasks(data.tasks);
      } else if (data.type === "projection" || data.type === "projection_clear" || data.type === "workspace_module") {
        workspace?.handle(data); // projection_queue/_error braucht der Workspace nicht, Fehler stehen im Chat
      }
    };
  }
  renderConnection();
  connect();

  if (window.trinityAPI && window.trinityAPI.onWinJ) {
    window.trinityAPI.onWinJ(() => {
      send({ type: "wake" });
    });
  }

  // Win+B — schaltet den Builder-Modus um (an/aus), siehe electron/main.js.
  if (window.trinityAPI && window.trinityAPI.onToggleBuilder) {
    window.trinityAPI.onToggleBuilder(() => {
      if (window.TrinityBuilder?.isOpen()) {
        closeBuilderMode();
      } else {
        openBuilderMode();
      }
    });
  }
})();
