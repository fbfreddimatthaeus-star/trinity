"use strict";

// Global Capture (Zieldatei 46.2, Produktreife Schritt 5f, PROTOTYP hinter capture.enabled, Standard aus).
// Kompakter Dialog im HUD: Text, Art (Vorschlag nach festen Regeln, frei änderbar), Kontext und Ziel stehen
// vor dem Speichern da. Gespeichert wird nur über capture_save mit Bestätigung capture_saved; „Frage“ kommt
// nur in die Chat-Eingabe, gesendet wird von Hand. Kein Modell deutet den Text, nichts wird ausgeführt.
(function (root, factory) {
  // Browser: window.TrinityCapture; Node: require() für electron/test/capture.test.js
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.TrinityCapture = factory();
})(typeof self !== "undefined" ? self : this, () => {
  const KINDS = ["note", "task", "memory", "question"];
  const WAIT_MS = 8000;
  const DAYS = "montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag";

  // Nur ein Vorschlag für die Auswahl, keine Handlung
  function suggestKind(text) {
    const t = String(text || "").trim().toLowerCase();
    if (/^(merk dir|merke dir|merken:)/.test(t)) return "memory";
    if (t.endsWith("?") || /^(wer|was|wann|wo|wie|warum|wieso|weshalb|welche[rsmn]?|kannst du|weißt du)\s/.test(t)) return "question";
    if (new RegExp(`^(todo|to-do|aufgabe|erledigen|nicht vergessen)\\b|\\b(muss|müssen|bis (morgen|heute abend|${DAYS}))\\b`).test(t)) return "task";
    return "note";
  }

  const pad = (n) => String(n).padStart(2, "0");

  // Ziel vor dem Speichern; ok=false sperrt „Übernehmen“ (Work: kein Merken, kein Chat)
  function target(kind, info, now = new Date()) {
    const label = info?.label || "Personal";
    const work = info?.context === "work";
    if ((kind === "memory" || kind === "question") && work) {
      return { ok: false, text: `Kontext ${label}: Merken und Fragen gehen nur im Kontext Personal` };
    }
    if (kind === "memory") return { ok: true, text: `Kontext ${label} → Fakten` };
    if (kind === "question") return { ok: true, text: `Kontext ${label} → Chat-Eingabe, du sendest selbst` };
    const day = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
    return { ok: true, text: `Kontext ${label} → ${info?.data_space || "Vault"} · Capture/${day}.md` };
  }

  // el: {dialog, input, kind, target, status, save, cancel}; deps: {send(obj) -> bool, toChat(text), notify(text), later?, cancelLater?, now?}
  function create(el, deps) {
    const later = deps.later || setTimeout;
    const cancelLater = deps.cancelLater || clearTimeout;
    let context = null;
    let pending = false;
    let timer = null;
    let chosen = false;
    let shortcutNote = "";

    function render() {
      const t = target(el.kind.value, context, deps.now ? deps.now() : new Date());
      el.target.textContent = t.text;
      el.save.disabled = !t.ok || pending;
    }
    function stopWaiting() {
      if (timer !== null) cancelLater(timer);
      timer = null;
      pending = false;
    }
    function open() {
      el.dialog.hidden = false;
      if (!el.input.value) chosen = false;
      el.status.textContent = shortcutNote;
      render();
      el.input.focus();
    }
    function close() {
      stopWaiting();
      el.dialog.hidden = true;
    }
    function save() {
      const text = el.input.value.trim();
      const kind = el.kind.value;
      if (pending || !target(kind, context).ok) return;
      if (!text) {
        el.status.textContent = "Leer, nichts gespeichert.";
        return;
      }
      if (kind === "question") {
        el.input.value = "";
        close();
        deps.toChat(text);
        return;
      }
      if (!deps.send({ type: "capture_save", kind, text })) {
        el.status.textContent = "Nicht gespeichert: Backend nicht erreichbar. Der Text bleibt hier stehen.";
        return;
      }
      pending = true;
      el.status.textContent = "Speichere …";
      render();
      timer = later(() => {
        timer = null;
        pending = false;
        el.status.textContent = "Keine Bestätigung vom Backend, nicht sicher gespeichert. Der Text bleibt hier stehen.";
        render();
      }, WAIT_MS);
    }
    function onMessage(data) {
      if (data?.type === "context_info") {
        context = data;
        if (!el.dialog.hidden) render();
        return;
      }
      if (data?.type !== "capture_saved" || !pending) return;
      stopWaiting();
      if (data.ok) {
        el.input.value = "";
        chosen = false;
        close();
        deps.notify(`Capture gespeichert (${data.context_label}): ${data.target}`);
      } else {
        el.status.textContent = data.error || "Nicht gespeichert.";
        render();
      }
    }

    el.input.addEventListener("input", () => {
      if (!chosen) el.kind.value = suggestKind(el.input.value);
      render();
    });
    el.kind.addEventListener("change", () => { chosen = true; render(); });
    el.save.addEventListener("click", save);
    el.cancel.addEventListener("click", close);
    el.dialog.addEventListener("keydown", (e) => {
      if (e.key === "Escape") { e.preventDefault(); close(); }
      if (e.key === "Enter" && e.ctrlKey) { e.preventDefault(); save(); }
    });

    return {
      open, close, save, onMessage,
      isOpen: () => !el.dialog.hidden,
      setShortcut(state) { shortcutNote = state?.error || ""; },
    };
  }

  return { KINDS, WAIT_MS, suggestKind, target, create };
});
