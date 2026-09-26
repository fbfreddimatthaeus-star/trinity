(() => {
  // Setup-Wizard (Beta-Vorbereitung 1.2) — Renderer. Alles Dynamische läuft
  // über textContent/createElement, nie innerHTML. Dateizugriffe und der
  // Key-Check passieren im Main-Prozess (setup-window.js) über window.setupAPI;
  // dieses Skript spricht nur mit dem Backend, um die Mikrofonliste zu holen
  // (nur das Backend kann sounddevice-Geräte listen) und nach dem Speichern
  // einen Neustart anzufordern, damit Mikrofon/Vault/Key wirksam werden.
  const WS_URL = "ws://localhost:8765";
  const RESTART_WAIT_MS = 10000;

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
    const focusTarget = { api_key: "api-key", microphone: "mic-select", vault: "vault-path" }[step];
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

  function applySetupInfo(info) {
    setupInfoReceived = true;
    fillMicrophones(Array.isArray(info.audio_devices) ? info.audio_devices : []);
    const xtts = $("tts-xtts");
    const radio = xtts.querySelector("input");
    if (info.xtts_available === false) {
      xtts.classList.add("disabled");
      radio.disabled = true;
      $("xtts-desc").textContent = "Nicht installiert — Trinity nutzt die Windows-Stimme.";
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

  async function connect() {
    const url = await wsUrl();
    try {
      ws = new WebSocket(url);
    } catch (err) {
      setTimeout(connect, 2000);
      return;
    }
    ws.onopen = () => ws.send(JSON.stringify({ type: "get_setup_info" }));
    ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        if (data.type === "setup_info") applySetupInfo(data);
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

  async function validateCurrentStep() {
    switch (currentStep()) {
      case "api_key":
        return validateKeyStep();
      case "microphone":
        answers.microphone = $("mic-select").value || null;
        return true;
      case "vault":
        return validateVaultStep();
      case "tts":
        answers.ttsEngine = document.querySelector('input[name="tts"]:checked').value;
        return true;
      default:
        return true;
    }
  }

  // ---------------------------------------------------------- Abschließen
  function waitForBackend(timeoutMs) {
    return new Promise((resolve) => {
      const started = Date.now();
      const timer = setInterval(() => {
        if (ws && ws.readyState === WebSocket.OPEN) {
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
      const stepForError = errors.apiKey ? "api_key" : errors.vaultPath ? "vault" : null;
      if (stepForError && state.steps.includes(stepForError)) {
        index = state.steps.indexOf(stepForError);
        renderStep();
      }
      setStatus(globalStatus, message, "error");
      return;
    }
    // Mikrofon/Vault/Key/Stimme werden beim Backend-Start gelesen -> Neustart.
    setStatus(globalStatus, "Gespeichert. Trinity startet neu…", "ok", true);
    const connected = await waitForBackend(RESTART_WAIT_MS);
    if (connected) {
      ws.send(JSON.stringify({ type: "restart_backend" }));
      await new Promise((resolve) => setTimeout(resolve, 400));
    }
    window.setupAPI.finish();
  }

  async function onNext() {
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
    if (state.values.hasKey) {
      $("api-key").placeholder = "Ein Key ist bereits gespeichert — leer lassen, um ihn zu behalten";
    }
    if (state.values.ttsEngine === "xtts") {
      document.querySelector('input[value="xtts"]').checked = true;
      $("tts-xtts").classList.add("selected");
      $("tts-pyttsx3").classList.remove("selected");
    }
    setStatus($("mic-status"), "Trinity Backend startet noch… bitte warte kurz.", "", true);

    $("key-help").addEventListener("click", () => window.setupAPI.openExternal("https://console.anthropic.com/settings/keys"));
    $("skip-key").addEventListener("click", () => {
      $("api-key").value = "";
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
    document.querySelectorAll('input[name="tts"]').forEach((radio) => {
      radio.addEventListener("change", () => {
        $("tts-pyttsx3").classList.toggle("selected", radio.value === "pyttsx3" && radio.checked);
        $("tts-xtts").classList.toggle("selected", radio.value === "xtts" && radio.checked);
      });
    });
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
