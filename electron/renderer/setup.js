(() => {
  // Setup-Wizard (Beta-Vorbereitung 1.2) — Renderer. Alles Dynamische läuft
  // über textContent/createElement, nie innerHTML. Dateizugriffe und der
  // Key-Check passieren im Main-Prozess (setup-window.js) über window.setupAPI;
  // dieses Skript spricht nur mit dem Backend, um die Mikrofonliste zu holen
  // (nur das Backend kann sounddevice-Geräte listen) und nach dem Speichern
  // einen Neustart anzufordern, damit Mikrofon/Vault/Key wirksam werden.
  const WS_URL = "ws://localhost:8765";
  const RESTART_WAIT_MS = 10000;
  // Zieldatei 27.1 Punkt 10: nach dem Neustart prüft das Backend Ollama, Modell, Stimme, Mikrofon, Gedächtnis
  const RECONNECT_WAIT_MS = 60000;
  const CHECK_WAIT_MS = 150000;   // der erste Modellaufruf lädt das Modell (Backend wartet bis 120 s)

  const $ = (id) => document.getElementById(id);
  const sections = [...document.querySelectorAll(".step")];
  const nextBtn = $("next-btn");
  const backBtn = $("back-btn");
  const globalStatus = $("global-status");

  let state = null; // { mode, steps, values, defaultVaultPath }
  let index = 0;
  const answers = {};
  let ws = null;
  let setupInfoReceived = false;
  let unknownKeyPending = false; // Key war nicht prüfbar -> zweiter Klick speichert trotzdem
  let connects = 0;              // zählt geöffnete Verbindungen, so erkennt finish() das neu gestartete Backend
  let pendingCheck = null;       // wartet auf function_test_result
  let checkShown = false;        // Funktionstest sichtbar -> „Fertig“ schließt nur noch
  // Anhang D.5/D.6 (2026-11-09): Name wie in setup-logic.js geprüft, Aussehen mit Live-Vorschau
  const NAME_RE = /^[A-Za-zÀ-ÖØ-öø-ÿ][A-Za-zÀ-ÖØ-öø-ÿ' .-]{0,39}$/;
  const KEY_LINKS = {
    groq: "https://console.groq.com/keys",
    gemini: "https://aistudio.google.com/app/apikey",
    openrouter: "https://openrouter.ai/settings/keys",
  };
  const Appearance = window.TrinityAppearance;
  let appearance = Appearance ? Appearance.sanitize({}) : null;
  const radioValue = (name) => (document.querySelector(`input[name="${name}"]:checked`) || {}).value;
  function setRadio(name, value) {
    const radio = document.querySelector(`input[name="${name}"][value="${value}"]`);
    if (radio) radio.checked = true;
    markSegments();
  }
  function markSegments() {
    document.querySelectorAll(".seg .choice").forEach((label) => {
      label.classList.toggle("selected", Boolean(label.querySelector("input:checked")));
    });
  }

  // ------------------------------------------------------------------ Helfer
  function setStatus(el, text, kind, withSpinner) {
    el.textContent = "";
    el.className = "status" + (kind ? " " + kind : "");
    if (withSpinner) {
      const spinner = document.createElement("span");
      spinner.className = "spinner";
      el.appendChild(spinner);
    }
    el.appendChild(document.createTextNode(text || ""));
  }

  function currentStep() {
    return state.steps[index];
  }

  function busy(on) {
    nextBtn.disabled = on;
    backBtn.disabled = on;
  }

  // ------------------------------------------------------------- Darstellung
  function renderDots() {
    const dots = $("dots");
    dots.textContent = "";
    state.steps.forEach((_, i) => {
      const dot = document.createElement("span");
      dot.className = "dot" + (i < index ? " done" : i === index ? " current" : "");
      dots.appendChild(dot);
    });
  }

  function renderStep() {
    const step = currentStep();
    sections.forEach((section) => {
      const visible = section.dataset.step === step;
      section.hidden = !visible;
      if (visible) {
        const count = section.querySelector(".count");
        if (count) count.textContent = `Schritt ${index + 1} von ${state.steps.length}`;
      }
    });
    setStatus(globalStatus, "", "");
    backBtn.hidden = index === 0;
    const last = index === state.steps.length - 1;
    nextBtn.textContent = unknownKeyPending && step === "api_key" ? "Trotzdem speichern" : last ? "Fertig" : "Weiter";
    renderDots();
    const focusTarget = { welcome: "age-confirm", api_key: "key-groq", microphone: "mic-select", vault: "vault-path", permissions: "perm-path" }[step];
    if (focusTarget) $(focusTarget).focus();
  }

  // -------------------------------------------------------------- Mikrofone
  function fillMicrophones(devices) {
    const select = $("mic-select");
    const wanted = (state && state.values && state.values.microphone) || "";
    select.textContent = "";
    const standard = document.createElement("option");
    standard.value = "";
    standard.textContent = "Standard-Mikrofon (Windows)";
    select.appendChild(standard);
    devices.forEach((device) => {
      const option = document.createElement("option");
      option.value = device.name;
      option.textContent = device.default ? `${device.name} (Standard)` : device.name;
      select.appendChild(option);
    });
    select.value = devices.some((d) => d.name === wanted) ? wanted : "";
    if (devices.length === 0) {
      setStatus($("mic-status"), "Kein Mikrofon erkannt. Trinity funktioniert trotzdem — du kannst per Text schreiben.", "warn");
    } else {
      setStatus($("mic-status"), "", "");
    }
  }

  // Anhang D.7: Stimme — nur die deutschen Windows-Stimmen, die es auf diesem PC wirklich gibt
  function fillVoices(voices) {
    const select = $("voice-de");
    const wanted = (state.values.voice && state.values.voice.voiceDe) || select.value;
    while (select.options.length > 1) select.remove(1);
    for (const voice of voices) {
      if (voice.lang !== "de" || typeof voice.id !== "string") continue;
      const gender = { female: "weiblich", male: "männlich" }[voice.gender];
      select.add(new Option(`${String(voice.name).replace(/ Desktop$/, "")}${gender ? ` (${gender})` : ""}`, voice.id));
    }
    select.value = [...select.options].some((o) => o.value === wanted) ? wanted : "";
  }

  function voiceChoice() {
    return { voiceDe: $("voice-de").value, voiceEn: radioValue("voice_en") || "af_heart",
      rate: radioValue("rate") || "normal", pitch: radioValue("pitch") || "normal",
      piperVoice: $("voice-piper").value || "de_DE-kerstin-low" };
  }

  function markEngines() {
    for (const engine of ["piper", "pyttsx3", "xtts"]) {
      $(`tts-${engine}`).classList.toggle("selected", radioValue("tts") === engine);
    }
  }

  // Anhang D.7: Piper-Stimmen — installierte sofort nutzbar, fehlende auf Knopfdruck laden (ca. 67 MB)
  const piperInstalled = new Map();
  function fillPiper(voices) {
    const select = $("voice-piper");
    const wanted = (state.values.voice && state.values.voice.piperVoice) || select.value;
    while (select.options.length) select.remove(0);
    for (const voice of voices) {
      if (typeof voice.id !== "string") continue;
      piperInstalled.set(voice.id, voice.installed === true);
      select.add(new Option(`${voice.label}${voice.installed ? "" : ` — noch laden (${voice.size_mb} MB)`}`, voice.id));
    }
    if ([...select.options].some((o) => o.value === wanted)) select.value = wanted;
    markPiper();
  }
  function markPiper() {
    const missing = Boolean($("voice-piper").value) && piperInstalled.get($("voice-piper").value) === false;
    $("piper-get").hidden = !missing;
  }
  function getPiperVoice() {
    if (!ws || ws.readyState !== WebSocket.OPEN) return;
    $("piper-get").disabled = true;
    setStatus($("piper-status"), "Lade Stimme …", "", true);
    ws.send(JSON.stringify({ type: "piper_voice_get", voice: $("voice-piper").value }));
  }
  function applyPiperVoice(data) {
    if (data.type === "piper_voice_progress") {
      setStatus($("piper-status"), `Lade Stimme … ${Math.round((data.fraction || 0) * 100)} %`, "", true);
      return;
    }
    $("piper-get").disabled = false;
    setStatus($("piper-status"), data.message || "", data.ok ? "ok" : "error");
    if (data.ok) {
      piperInstalled.set(data.voice, true);
      const option = [...$("voice-piper").options].find((o) => o.value === data.voice);
      if (option) option.text = option.text.replace(/ — noch laden \(\d+ MB\)$/, "");
      markPiper();
    }
  }

  function previewVoice(lang) {
    if (!ws || ws.readyState !== WebSocket.OPEN) {
      setStatus($("tts-status"), "Trinity Backend startet noch… bitte gleich noch einmal.", "warn");
      return;
    }
    const v = voiceChoice();
    ws.send(JSON.stringify({ type: "tts_preview", lang, voice_de: v.voiceDe, voice_en: v.voiceEn, rate: v.rate, pitch: v.pitch,
      piper_voice: v.piperVoice, engine: radioValue("tts") }));
    setStatus($("tts-status"), "Trinity spricht gleich die Probe…", "");
  }

  function testMicrophone() {
    if (!ws || ws.readyState !== WebSocket.OPEN) {
      setStatus($("mic-status"), "Trinity Backend startet noch… bitte gleich noch einmal.", "warn");
      return;
    }
    $("mic-test").disabled = true;
    setStatus($("mic-status"), "Ich höre zu — sprich jetzt einen Satz.", "", true);
    ws.send(JSON.stringify({ type: "mic_test", device: $("mic-select").value || "" }));
  }

  function applyMicTest(data) {
    $("mic-test").disabled = false;
    setStatus($("mic-status"), data.message || "", data.ok ? "ok" : "warn");
  }

  function applySetupInfo(info) {
    setupInfoReceived = true;
    fillMicrophones(Array.isArray(info.audio_devices) ? info.audio_devices : []);
    fillVoices(Array.isArray(info.windows_voices) ? info.windows_voices : []);
    fillPiper(Array.isArray(info.piper_voices) ? info.piper_voices : []);
    const xtts = $("tts-xtts");
    const radio = xtts.querySelector("input");
    if (info.xtts_available === false) {
      xtts.classList.add("disabled");
      radio.disabled = true;
      $("xtts-desc").textContent = "Nicht installiert — Trinity nutzt die Windows-Stimme.";
    }
  }

  // ------------------------------------------- Hardware (2026-11-07, Kriterium 6)
  const MODE_LABELS = { local: "Lokal", mixed: "Gemischt", cloud: "Cloudbasiert" };
  const modelRows = new Map(); // Modellname -> { status, button }

  function applyHardware(info) {
    const gpu = (info.gpus || []).filter((g) => g.vram_gb).sort((a, b) => b.vram_gb - a.vram_gb)[0];
    const gpuText = gpu ? `Grafikkarte: ${gpu.name} (${gpu.vram_gb} GB)` : "Keine passende Grafikkarte erkannt";
    const disk = info.disk_free_gb == null ? "" : ` · Freier Platz für Modelle: ${info.disk_free_gb} GB`;
    $("hw-info").textContent = `${gpuText} · Arbeitsspeicher: ${info.ram_gb ? `${info.ram_gb} GB` : "unbekannt"}${disk}`;
    const rec = info.recommendation || {};
    $("hw-rec").textContent = `${rec.text || ""} Empfohlenes Betriebsmodell: ${MODE_LABELS[rec.mode] || "Lokal"}.`;
    modelRows.clear();
    $("hw-models").replaceChildren(...(rec.models || []).map((model) => modelRow(model, info)));
    // 2026-11-17 (Nutzer-Auftrag): jedes Ollama-Modell laden — Auswahl-Liste ohne die Empfehlung, dazu ein freier Name
    const recommended = new Set((rec.models || []).map((m) => m.name));
    $("hw-catalog").replaceChildren(...(info.catalog || []).filter((m) => !recommended.has(m.name) && !m.installed)
      .map((model) => modelRow(model, info)));
    for (const name of pulling) if (!modelRows.has(name)) modelRows.set(name, { status: $("hw-free-status"), button: null });
    $("hw-free-pull").disabled = info.ollama_reachable === false;
    applyRoles(info);
    if (info.ollama_reachable === false && (rec.models || []).some((m) => !m.installed)) {
      setStatus($("hw-status"), "Ollama läuft gerade nicht — Modelle lassen sich laden, sobald es läuft.", "warn");
    }
    // Anhang D.11: fehlt Ollama, installiert das Setup es auf Knopfdruck (nach Bestätigung)
    $("ollama-install").hidden = info.ollama_installed !== false;
    if (info.ollama_reachable === true) stopOllamaWatch();
  }

  const pulling = new Set();   // laufende Downloads überleben das Neuzeichnen nach hardware_get
  function startPull(name, status) {
    pulling.add(name);
    setStatus(status, "startet …", "", true);
    ws.send(JSON.stringify({ type: "model_pull", model: name }));
  }

  function modelRow(model, info) {
    const row = document.createElement("div");
    row.className = "row";
    row.style.alignItems = "center";
    row.style.margin = "6px 0";
    const text = document.createElement("span");
    text.style.flex = "1";
    text.textContent = `${model.name} — ${model.why} (${model.size_gb} GB)${model.too_big ? " · größer als dein Speicher: laden geht, zuweisen nicht" : ""}${model.no_space ? " · zu wenig freier Platz auf der Festplatte" : ""}`;
    const status = document.createElement("span");
    status.className = "status";
    status.style.margin = "0 8px";
    row.append(text, status);
    let button = null;
    if (model.installed) {
      setStatus(status, "installiert", "ok");
    } else {
      button = document.createElement("button");
      button.className = "btn ghost";
      button.type = "button";
      button.textContent = "Laden";
      button.disabled = info.ollama_reachable === false || pulling.has(model.name);
      button.title = info.ollama_reachable === false ? "Ollama läuft nicht — erst Ollama starten." : `${model.size_gb} GB herunterladen`;
      if (pulling.has(model.name)) setStatus(status, "lädt …", "", true);
      button.addEventListener("click", () => {
        button.disabled = true;
        startPull(model.name, status);
      });
      row.append(button);
    }
    modelRows.set(model.name, { status, button });
    return row;
  }

  function pullFreeName() {
    const name = $("hw-free-name").value.trim();
    if (!name || !ws || ws.readyState !== WebSocket.OPEN) return;
    modelRows.set(name, { status: $("hw-free-status"), button: null });
    startPull(name, $("hw-free-status"));
  }

  // 2026-11-17: installierte Modelle den Rollen zuweisen (WS `model_assign`, das Backend prüft die Fähigkeit über Ollama)
  const ROLE_LABELS = { primary: "Hauptmodell", fallback: "Rückfall", code: "Code", vision: "Bilder" };
  function applyRoles(info) {
    const installed = info.installed || [];
    const rows = [];
    for (const [role, current] of installed.length ? Object.entries(info.roles || {}) : []) {
      const select = document.createElement("select");
      select.setAttribute("aria-label", `${ROLE_LABELS[role] || role}-Modell`);
      const match = installed.find((m) => m === current || m === `${current}:latest`);
      if (!match) select.append(new Option(current ? `${current} (nicht installiert)` : "— wählen —", ""));
      for (const m of installed) select.append(new Option(m, m));
      select.value = match || "";
      select.addEventListener("change", () => {
        if (!select.value || !ws || ws.readyState !== WebSocket.OPEN) return;
        setStatus($("hw-roles-status"), "Prüfe und speichere …", "", true);
        ws.send(JSON.stringify({ type: "model_assign", role, model: select.value }));
      });
      const label = document.createElement("label");
      label.textContent = ROLE_LABELS[role] || role;
      rows.push(label, select);
    }
    $("hw-roles").replaceChildren(...rows);
  }

  function applyAssigned(data) {
    setStatus($("hw-roles-status"), data.message || "", data.ok ? "ok" : "error");
    ws.send(JSON.stringify({ type: "hardware_get" }));   // Auswahl neu zeichnen (bei Ablehnung zurück auf das alte Modell)
  }

  let ollamaWatch = null;
  function stopOllamaWatch() {
    if (ollamaWatch) clearInterval(ollamaWatch);
    ollamaWatch = null;
  }

  function installOllama() {
    const ok = window.confirm("Trinity lädt jetzt den offiziellen Ollama-Installer von ollama.com (ca. 1,7 GB) "
      + "und startet ihn. Der Installer hat eigene Schritte. Fortfahren?");
    if (!ok || !ws || ws.readyState !== WebSocket.OPEN) return;
    $("ollama-install-btn").disabled = true;
    setStatus($("ollama-install-status"), "Lade Installer …", "", true);
    ws.send(JSON.stringify({ type: "ollama_install" }));
  }

  function applyOllamaInstall(data) {
    const status = $("ollama-install-status");
    if (data.type === "ollama_install_progress") {
      setStatus(status, `Lade Installer … ${Math.round((data.fraction || 0) * 100)} %`, "", true);
      return;
    }
    if (data.type !== "ollama_install_done") return;
    setStatus($("hw-status"), data.message || "", data.ok ? "ok" : "error");
    setStatus(status, "", "");
    $("ollama-install-btn").disabled = false;
    if (data.ok && !ollamaWatch) {
      // bis Ollama läuft alle 5 s neu fragen (höchstens 15 min), dann erscheinen die Modelle mit „Laden“
      const until = Date.now() + 15 * 60 * 1000;
      ollamaWatch = setInterval(() => {
        if (Date.now() > until) stopOllamaWatch();
        else if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: "hardware_get" }));
      }, 5000);
    }
  }

  function applyPull(data) {
    const row = modelRows.get(data.model);
    if (!row) return;
    if (data.type === "model_pull_progress") {
      setStatus(row.status, `${Math.round((data.fraction || 0) * 100)} %`, "", true);
      return;
    }
    pulling.delete(data.model);
    if (data.ok) {
      setStatus(row.status, "installiert", "ok");
      if (row.button) row.button.remove();
      ws.send(JSON.stringify({ type: "hardware_get" }));   // neues Modell in den Rollen wählbar
    } else {
      setStatus(row.status, data.message || "Fehler", "error");
      if (row.button) row.button.disabled = false;
    }
  }

  // Verbindung zum Backend: wird bis zum Erfolg alle 2s neu versucht (das
  // Backend startet oft erst, wenn der Wizard schon offen ist).
  // B7 (2026-09-26): Token des Backends an die Adresse hängen (backend/main.py make_ws_token_check).
  async function wsUrl() {
    try {
      const token = await window.setupAPI?.getWsToken?.();
      return token ? `${WS_URL}/?token=${encodeURIComponent(token)}` : WS_URL;
    } catch (_err) {
      return WS_URL;
    }
  }

  // ------------------------------------------------- Wallet (Zieldatei 4.6, optional)
  let walletPositions = [];
  let walletChecked = false;
  function applyWallet(data) {
    if (data.type === "wallet_result") {
      setStatus($("wallet-status"), data.message || "", data.ok ? "ok" : "error");
      return;
    }
    if (data.type === "wallet_created") {
      const list = $("wallet-word-list");
      while (list.firstChild) list.removeChild(list.firstChild);
      for (const word of data.words || []) {
        const li = document.createElement("li");
        li.textContent = word;
        list.appendChild(li);
      }
      walletPositions = Array.isArray(data.positions) ? data.positions : [];
      $("wallet-check-hint").textContent = `Zur Kontrolle: tippe Wort ${walletPositions.join(" und Wort ")} von deinem Zettel ab.`;
      const row = $("wallet-check-row");
      while (row.firstChild) row.removeChild(row.firstChild);
      for (const pos of walletPositions) {
        const input = document.createElement("input");
        input.type = "text";
        input.dataset.position = String(pos);
        input.placeholder = `Wort ${pos}`;
        input.setAttribute("autocomplete", "off");
        input.setAttribute("aria-label", `Wort Nummer ${pos}`);
        row.appendChild(input);
      }
      $("wallet-words").hidden = false;
      $("wallet-create").hidden = true;
      return;
    }
    // wallet_check_result: richtig oder Prüfung vorbei -> Wörter weg, nie wieder angezeigt
    setStatus($("wallet-status"), data.message || "", data.result === true ? "ok" : "error");
    if (data.result !== false) {
      const list = $("wallet-word-list");
      while (list.firstChild) list.removeChild(list.firstChild);
      $("wallet-words").hidden = true;
      walletChecked = data.result === true;
      $("wallet-enable-row").hidden = !walletChecked;
    }
  }
  function sendWallet(payload) {
    if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(payload));
    else setStatus($("wallet-status"), "Trinity Backend startet noch… bitte gleich noch einmal.", "error");
  }

  // Zieldatei 27.1 Punkt 9: freigegebene Ordner — prüfen und speichern macht das Backend (file_access.py), hier nur Anzeige
  function sendFileAccess(payload) {
    if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(payload));
    else setStatus($("perm-status"), "Trinity Backend startet noch… bitte gleich noch einmal.", "error");
  }

  function applyFileAccess(data) {
    const list = $("perm-folders");
    list.textContent = "";
    const folders = Array.isArray(data.folders) ? data.folders : [];
    if (!folders.length) {
      const empty = document.createElement("li");
      empty.className = "detail";
      empty.textContent = "Noch kein Ordner freigegeben.";
      list.appendChild(empty);
    }
    for (const folder of folders) {
      const item = document.createElement("li");
      const path = document.createElement("span");
      path.className = "path";
      path.textContent = folder.path;
      const detail = document.createElement("span");
      detail.className = "detail";
      detail.textContent = (folder.write ? "lesen und ändern" : "nur lesen") + (folder.cloud ? " · Cloud" : "");
      const remove = document.createElement("button");
      remove.className = "btn ghost";
      remove.type = "button";
      remove.textContent = "Entziehen";
      remove.addEventListener("click", () => sendFileAccess({ type: "file_access_remove", path: folder.path }));
      item.append(path, detail, remove);
      list.appendChild(item);
    }
    if (data.type === "file_access_saved") {
      setStatus($("perm-status"), data.message || "", data.ok ? "ok" : "error");
      if (data.ok) $("perm-path").value = "";
    }
  }

  async function connect() {
    const url = await wsUrl();
    try {
      ws = new WebSocket(url);
    } catch (err) {
      setTimeout(connect, 2000);
      return;
    }
    ws.onopen = () => {
      connects += 1;
      ws.send(JSON.stringify({ type: "get_setup_info" }));
      ws.send(JSON.stringify({ type: "hardware_get" }));
      ws.send(JSON.stringify({ type: "file_access_get" }));
    };
    ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        if (data.type === "setup_info") applySetupInfo(data);
        else if (data.type === "hardware_info") applyHardware(data);
        else if (data.type === "model_pull_progress" || data.type === "model_pull_done") applyPull(data);
        else if (data.type === "model_assigned") applyAssigned(data);
        else if (data.type === "ollama_install_progress" || data.type === "ollama_install_done") applyOllamaInstall(data);
        else if (data.type === "mic_test_result") applyMicTest(data);
        else if (data.type === "piper_voice_progress" || data.type === "piper_voice_done") applyPiperVoice(data);
        else if (data.type === "wallet_created" || data.type === "wallet_check_result" || data.type === "wallet_result") applyWallet(data);
        else if (data.type === "function_test_result" && pendingCheck) pendingCheck(data);
        else if (data.type === "file_access_info" || data.type === "file_access_saved") applyFileAccess(data);
      } catch (err) {
        /* ignorieren */
      }
    };
    ws.onclose = () => setTimeout(connect, 2000);
    ws.onerror = () => {};
  }

  // -------------------------------------------------------- Schritt prüfen
  async function validateKeyStep() {
    const status = $("key-status");
    // 2026-11-07: Schlüssel der Cloud-Anbieter — leer heißt „unverändert lassen“; geprüft wird im Main-Prozess
    answers.keys = {};
    for (const provider of ["groq", "gemini", "openrouter"]) {
      const value = $(`key-${provider}`).value.trim();
      if (value) answers.keys[provider] = value;
    }
    const key = $("api-key").value.trim();
    if (!key) {
      answers.apiKey = ""; // leer = übersprungen (Key bleibt wie er war)
      return true;
    }
    if (unknownKeyPending) {
      answers.apiKey = key; // Nutzer hat bewusst "Trotzdem speichern" gewählt
      return true;
    }
    setStatus(status, "Prüfe Key bei Anthropic…", "", true);
    const result = await window.setupAPI.validateKey(key);
    if (result.status === "valid") {
      setStatus(status, "Key gültig.", "ok");
      answers.apiKey = key;
      return true;
    }
    if (result.status === "unknown") {
      unknownKeyPending = true;
      setStatus(status, `${result.message} Du kannst ihn trotzdem speichern.`, "warn");
      nextBtn.textContent = "Trotzdem speichern";
      return false;
    }
    setStatus(status, result.message, "error");
    return false;
  }

  async function validateVaultStep() {
    const status = $("vault-status");
    setStatus(status, "Prüfe Ordner…", "", true);
    const result = await window.setupAPI.checkVault($("vault-path").value);
    if (!result.ok) {
      setStatus(status, result.error, "error");
      return false;
    }
    $("vault-path").value = result.normalized;
    answers.vaultPath = result.normalized;
    setStatus(status, "Ordner ist bereit.", "ok");
    return true;
  }

  // --------------------------------------------- Aussehen (Anhang D.6, Stufe 1)
  function renderAppearance() {
    if (!Appearance) return;
    Appearance.apply(document, appearance, ":root");           // Vorschau im Setup selbst
    document.querySelectorAll(".preset").forEach((card) => card.setAttribute("aria-checked", String(card.dataset.preset === appearance.preset)));
    const accent = appearance.accent || Appearance.PRESETS[appearance.preset].accent;
    $("accent-color").value = accent.toLowerCase();
    $("accent-value").textContent = appearance.accent ? `${accent} (eigene Farbe)` : `${accent} (Voreinstellung)`;
    setRadio("fontscale", appearance.font_scale);
    setRadio("contrast", appearance.contrast);
  }

  function buildPresets() {
    if (!Appearance) return;
    const grid = $("preset-grid");
    grid.textContent = "";
    for (const [id, preset] of Object.entries(Appearance.PRESETS)) {
      const card = document.createElement("button");
      card.type = "button";
      card.className = "preset";
      card.dataset.preset = id;
      card.setAttribute("role", "radio");
      const swatches = document.createElement("span");
      swatches.className = "swatches";
      for (const color of [preset.bg, preset.surface2, preset.border, preset.accent]) {
        const swatch = document.createElement("i");
        swatch.style.background = color;
        swatches.appendChild(swatch);
      }
      const label = document.createElement("span");
      label.textContent = preset.label;
      card.append(swatches, label);
      card.addEventListener("click", () => {
        appearance = Appearance.sanitize({ ...appearance, preset: id, accent: "" });
        renderAppearance();
      });
      grid.appendChild(card);
    }
  }

  async function testKey(provider) {
    const status = $(`key-status-${provider}`);
    const value = $(`key-${provider}`).value.trim();
    if (!value) {
      setStatus(status, "Erst einen Schlüssel eintragen.", "warn");
      return;
    }
    setStatus(status, "Teste …", "", true);
    const result = await window.setupAPI.testKey(provider, value);
    setStatus(status, result.message, result.status === "valid" ? "ok" : result.status === "invalid" ? "error" : "warn");
  }

  // Zieldatei 8.4: Felder des Junior-Modus nur zeigen, wenn „jünger als 18“ gewählt ist; mit Eltern-PIN gesperrt
  function renderJunior() {
    const locked = Boolean(state.values && state.values.juniorLocked);
    const junior = $("age-junior").checked && !locked;
    const under16 = $("age-group").value === "u16";
    $("age-choice").hidden = locked;
    $("junior-choice").hidden = locked;
    $("junior-locked").hidden = !locked;
    $("junior-fields").hidden = !junior;
    $("parent-consent-choice").hidden = !under16;
    $("junior-pin-optional").hidden = under16;
  }

  async function validateCurrentStep() {
    switch (currentStep()) {
      case "welcome":
        if (state.values.juniorLocked) return true;            // mit Eltern-PIN ändert die Einrichtung das Alter nicht
        if ($("age-junior").checked) {
          // Zieldatei 8.4: Junior-Modus — unter 16 nur mit Einwilligung und Eltern-PIN, 16–17 PIN freiwillig
          const group = $("age-group").value;
          const pin = $("junior-pin").value.trim();
          if (group === "u16" && !$("parent-consent").checked) {
            setStatus($("welcome-status"), "Unter 16 geht Trinity nur mit Einwilligung eines Elternteils.", "error");
            return false;
          }
          if ((group === "u16" || pin) && !/^\d{4,12}$/.test(pin)) {
            setStatus($("welcome-status"), "Die Eltern-PIN braucht 4 bis 12 Ziffern.", "error");
            return false;
          }
          delete answers.ageConfirmed;
          Object.assign(answers, { ageGroup: group, juniorPin: pin, parentConsent: $("parent-consent").checked });
          return true;
        }
        if (!$("age-confirm").checked) {
          setStatus($("welcome-status"), "Bitte bestätige dein Alter.", "error");
          return false;
        }
        delete answers.ageGroup;
        answers.ageConfirmed = true;
        return true;
      case "behavior": {
        const name = $("user-name").value.trim();
        if (name && !NAME_RE.test(name)) {
          setStatus($("behavior-status"), "Der Name darf nur Buchstaben, Leerzeichen, Punkt, Apostroph und Bindestrich enthalten.", "error");
          return false;
        }
        answers.behavior = { address: radioValue("addr"), tone: radioValue("tone"), length: radioValue("length"),
          humor: radioValue("humor") === "an", name };
        return true;
      }
      case "appearance":
        if (appearance) answers.appearance = { ...appearance };
        return true;
      case "hardware": {
        const mode = document.querySelector('input[name="opmode"]:checked').value;
        if (mode === "cloud" && !$("cloud-consent").checked) {
          setStatus($("mode-status"), "Für „Cloudbasiert“ bitte den Haken bei der Zustimmung setzen — oder Lokal/Gemischt wählen.", "error");
          $("mode-status").scrollIntoView({ block: "nearest" });
          return false;
        }
        answers.operatingMode = mode;
        answers.cloudConsent = mode === "cloud";
        return true;
      }
      case "api_key":
        return validateKeyStep();
      case "microphone":
        answers.microphone = $("mic-select").value || null;
        return true;
      case "vault":
        return validateVaultStep();
      case "tts":
        answers.ttsEngine = document.querySelector('input[name="tts"]:checked').value;
        answers.voice = voiceChoice();
        return true;
      case "wallet":
        if (!$("wallet-words").hidden) {
          setStatus($("wallet-status"), "Bitte erst die zwei Wörter prüfen — sonst sind sie nirgends gesichert.", "error");
          return false;
        }
        answers.wallet = { enabled: walletChecked && $("wallet-enable").checked };
        return true;
      default:
        return true;
    }
  }

  // ---------------------------------------------------------- Abschließen
  const isOpen = () => ws && ws.readyState === WebSocket.OPEN;
  const waitForBackend = (timeoutMs) => waitFor(isOpen, timeoutMs);

  function waitFor(condition, timeoutMs) {
    return new Promise((resolve) => {
      const started = Date.now();
      const timer = setInterval(() => {
        if (condition()) {
          clearInterval(timer);
          resolve(true);
        } else if (Date.now() - started > timeoutMs) {
          clearInterval(timer);
          resolve(false);
        }
      }, 250);
    });
  }

  async function finish() {
    setStatus(globalStatus, "Speichere Einstellungen…", "", true);
    const result = await window.setupAPI.save(answers);
    if (!result.ok) {
      const errors = result.errors || {};
      const message = result.error || Object.values(errors)[0] || "Die Einstellungen konnten nicht gespeichert werden.";
      const stepForError = errors.ageConfirmed ? "welcome" : errors.operatingMode ? "hardware" : errors.behavior ? "behavior"
        : errors.apiKey ? "api_key" : errors.vaultPath ? "vault" : null;
      if (stepForError && state.steps.includes(stepForError)) {
        index = state.steps.indexOf(stepForError);
        renderStep();
      }
      setStatus(globalStatus, message, "error");
      return;
    }
    // Mikrofon/Vault/Key/Stimme werden beim Backend-Start gelesen -> Neustart.
    setStatus(globalStatus, "Gespeichert. Trinity startet neu…", "ok", true);
    if (!(await waitForBackend(RESTART_WAIT_MS))) return window.setupAPI.finish();
    const before = connects;
    ws.send(JSON.stringify({ type: "restart_backend" }));
    // Ohne Neustart (Backend nicht überwacht) oder ohne Antwort schließt der Wizard wie bisher.
    if (!(await waitFor(() => connects > before && isOpen(), RECONNECT_WAIT_MS))) return window.setupAPI.finish();
    sections.forEach((section) => { section.hidden = true; });
    $("dots").textContent = "";
    backBtn.hidden = true;
    $("check").hidden = false;
    setStatus(globalStatus, "Prüfe Ollama, Hauptmodell, Stimme, Mikrofon und Gedächtnis…", "", true);
    const report = await runFunctionTest();
    if (!report || report.skipped) return window.setupAPI.finish();
    showCheck(report);
  }

  function runFunctionTest() {
    return new Promise((resolve) => {
      const timer = setTimeout(() => { pendingCheck = null; resolve(null); }, CHECK_WAIT_MS);
      pendingCheck = (data) => { clearTimeout(timer); pendingCheck = null; resolve(data); };
      ws.send(JSON.stringify({ type: "function_test" }));
    });
  }

  function showCheck(result) {
    const list = $("check-list");
    list.textContent = "";
    (result.checks || []).forEach((check) => {
      const item = document.createElement("li");
      item.className = check.ok === true ? "pass" : check.ok === false ? "fail" : "";
      const mark = document.createElement("span");
      mark.className = "mark";
      mark.setAttribute("aria-hidden", "true");
      mark.textContent = check.ok === true ? "✓" : check.ok === false ? "✗" : "–";
      const text = document.createElement("span");
      text.textContent = `${check.label}: `;
      const detail = document.createElement("span");
      detail.className = "detail";
      detail.textContent = check.detail;
      text.appendChild(detail);
      item.append(mark, text);
      list.appendChild(item);
    });
    setStatus(globalStatus, result.ready ? "Trinity ist bereit."
      : "Trinity läuft, aber nicht alles. Die Hinweise oben sagen, was zu tun ist.", result.ready ? "ok" : "error");
    checkShown = true;
    nextBtn.textContent = "Fertig";
  }

  async function onNext() {
    if (checkShown) return window.setupAPI.finish();
    busy(true);
    try {
      if (!(await validateCurrentStep())) return;
      unknownKeyPending = false;
      if (index < state.steps.length - 1) {
        index += 1;
        renderStep();
      } else {
        await finish();
      }
    } catch (err) {
      setStatus(globalStatus, "Etwas ist schiefgelaufen. Bitte versuche es nochmal.", "error");
    } finally {
      busy(false);
    }
  }

  // ------------------------------------------------------------------ Start
  async function init() {
    state = await window.setupAPI.getState();
    if (!state || !state.steps || state.steps.length === 0) {
      window.setupAPI.finish();
      return;
    }
    $("vault-path").value = state.values.vaultPath || state.defaultVaultPath;
    // Anhang D.4–D.6: Willkommen, Verhalten und Aussehen vorbelegen (beim erneuten Öffnen die gespeicherte Wahl)
    $("age-confirm").checked = Boolean(state.values.ageConfirmed);
    $("age-junior").checked = Boolean(state.values.ageGroup);
    if (state.values.ageGroup) $("age-group").value = state.values.ageGroup;
    renderJunior();
    const behavior = state.values.behavior || {};
    setRadio("addr", behavior.address || "du");
    setRadio("tone", behavior.tone || "locker");
    setRadio("length", behavior.length || "kurz");
    setRadio("humor", behavior.humor === false ? "aus" : "an");
    $("user-name").value = behavior.name || "";
    if (Appearance) appearance = Appearance.sanitize(state.values.appearance);
    buildPresets();
    renderAppearance();
    document.querySelectorAll(".seg input").forEach((radio) => radio.addEventListener("change", markSegments));
    $("accent-color").addEventListener("input", () => {
      appearance = Appearance.sanitize({ ...appearance, accent: $("accent-color").value });
      renderAppearance();
    });
    $("accent-reset").addEventListener("click", () => {
      appearance = Appearance.sanitize({ ...appearance, accent: "" });
      renderAppearance();
    });
    document.querySelectorAll('input[name="fontscale"], input[name="contrast"]').forEach((radio) => radio.addEventListener("change", () => {
      appearance = Appearance.sanitize({ ...appearance, font_scale: radioValue("fontscale"), contrast: radioValue("contrast") });
      renderAppearance();
    }));
    $("privacy-open").addEventListener("click", () => window.setupAPI.openPrivacy());
    $("age-confirm").addEventListener("change", () => {
      if ($("age-confirm").checked) $("age-junior").checked = false;
      setStatus($("welcome-status"), "", "");
      renderJunior();
    });
    $("age-junior").addEventListener("change", () => {
      if ($("age-junior").checked) $("age-confirm").checked = false;
      setStatus($("welcome-status"), "", "");
      renderJunior();
    });
    $("age-group").addEventListener("change", renderJunior);
    document.querySelectorAll(".key-test").forEach((button) => button.addEventListener("click", () => testKey(button.dataset.provider)));
    document.querySelectorAll(".key-link").forEach((button) => button.addEventListener("click", () => window.setupAPI.openExternal(KEY_LINKS[button.dataset.provider])));
    if (state.values.hasKey) {
      $("api-key").placeholder = "Ein Key ist bereits gespeichert — leer lassen, um ihn zu behalten";
    }
    for (const [provider, has] of Object.entries(state.values.providerKeys || {})) {
      if (has) $(`key-${provider}`).placeholder = "gespeichert — leer lassen, um ihn zu behalten";
    }
    // Zieldatei 1.1: vorgewählt ist das gespeicherte Betriebsmodell, sonst Lokal — nie die Empfehlung
    const mode = state.values.operatingMode || "local";
    const modeRadio = document.querySelector(`input[name="opmode"][value="${mode}"]`);
    if (modeRadio) modeRadio.checked = true;
    $("cloud-consent-text").textContent = state.values.cloudConsentText || $("cloud-consent-text").textContent;
    $("cloud-consent").checked = state.values.cloudConsent === true;
    const markMode = () => {
      for (const m of ["local", "mixed", "cloud"]) {
        $(`mode-${m}`).classList.toggle("selected", document.querySelector(`input[name="opmode"][value="${m}"]`).checked);
      }
      $("cloud-consent-row").hidden = !document.querySelector('input[name="opmode"][value="cloud"]').checked;
      $("cloud-consent-row").classList.toggle("selected", $("cloud-consent").checked);
      setStatus($("mode-status"), "", "");
    };
    document.querySelectorAll('input[name="opmode"]').forEach((radio) => radio.addEventListener("change", markMode));
    // die Zustimmung liegt unter dem sichtbaren Bereich — beim Wählen von „Cloudbasiert“ dorthin scrollen
    $("mode-cloud").addEventListener("change", () => $("cloud-consent-row").scrollIntoView({ block: "nearest" }));
    $("cloud-consent").addEventListener("change", markMode);
    markMode();
    const engineRadio = document.querySelector(`input[name="tts"][value="${state.values.ttsEngine}"]`);
    if (engineRadio) engineRadio.checked = true;
    markEngines();
    const voice = state.values.voice || {};
    setRadio("voice_en", voice.voiceEn || "af_heart");
    setRadio("rate", voice.rate || "normal");
    setRadio("pitch", voice.pitch || "normal");
    setStatus($("mic-status"), "Trinity Backend startet noch… bitte warte kurz.", "", true);

    $("key-help").addEventListener("click", () => window.setupAPI.openExternal("https://console.anthropic.com/settings/keys"));
    $("ollama-install-btn").addEventListener("click", installOllama);
    $("hw-free-pull").addEventListener("click", pullFreeName);
    $("hw-free-name").addEventListener("keydown", (e) => { if (e.key === "Enter") pullFreeName(); });
    $("wallet-create").addEventListener("click", () => {
      if (window.confirm("Wallet anlegen? Du bekommst gleich 12 Wörter, die du auf Papier notieren musst.")) sendWallet({ type: "wallet_create" });
    });
    $("wallet-check").addEventListener("click", () => {
      const answers = {};
      document.querySelectorAll("#wallet-check-row input").forEach((input) => { answers[input.dataset.position] = input.value.trim().toLowerCase(); });
      sendWallet({ type: "wallet_check", answers });
    });
    $("preview-de").addEventListener("click", () => previewVoice("de"));
    $("preview-en").addEventListener("click", () => previewVoice("en"));
    $("mic-test").addEventListener("click", testMicrophone);
    $("skip-key").addEventListener("click", () => {
      $("api-key").value = "";
      for (const provider of ["groq", "gemini", "openrouter"]) {
        $(`key-${provider}`).value = "";
        setStatus($(`key-status-${provider}`), "", "");
      }
      unknownKeyPending = false;
      setStatus($("key-status"), "", "");
      onNext();
    });
    $("api-key").addEventListener("input", () => {
      unknownKeyPending = false;
      nextBtn.textContent = index === state.steps.length - 1 ? "Fertig" : "Weiter";
    });
    $("vault-browse").addEventListener("click", async () => {
      const picked = await window.setupAPI.pickVaultDir($("vault-path").value);
      if (picked) $("vault-path").value = picked;
    });
    $("perm-add").addEventListener("click", () => {
      const path = $("perm-path").value.trim();
      if (path) sendFileAccess({ type: "file_access_add", path, write: false, cloud: false });
    });
    document.querySelectorAll('input[name="tts"]').forEach((radio) => radio.addEventListener("change", markEngines));
    $("voice-piper").addEventListener("change", markPiper);
    $("piper-get").addEventListener("click", getPiperVoice);
    nextBtn.addEventListener("click", onNext);
    backBtn.addEventListener("click", () => {
      if (index > 0) {
        index -= 1;
        renderStep();
      }
    });
    $("close-btn").addEventListener("click", () => window.setupAPI.finish());
    document.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && event.target.tagName !== "BUTTON" && !nextBtn.disabled) onNext();
    });

    renderStep();
    connect();
  }

  init();
})();
