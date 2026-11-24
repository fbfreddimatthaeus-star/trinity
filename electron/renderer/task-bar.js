(function (root, factory) {
  // Läuft im Browser (window.TrinityTaskBar — HUD und Ambient Display) UND in Node (require), damit die
  // Formatierung ohne Browser testbar ist (electron/test/task-bar.test.js).
  // Icons (Produktreife Schritt 3): icons.js; ohne sie (Ambient Display lädt sie nicht) bleibt die Zeile Text.
  if (typeof module === "object" && module.exports) {
    module.exports = factory(require("./icons.js"));
  } else {
    root.TrinityTaskBar = factory(root.TrinityIcons);
  }
})(typeof self !== "undefined" ? self : this, function (Icons) {
  // 2026-10-31 (Nutzer-Auftrag „Presence Layer + Worker Layer“) — Aufgaben-Leiste: was Trinity gerade im
  // Hintergrund tut. Das Backend schickt alle 2 s `task_update {tasks:[{task_id, task_type, description, status,
  // progress, current_step, started_at, estimated_completion, updates, cancellable, pausable}]}` (neueste oben).
  // Beispielzeile: "[Icon] Lernen: Quantencomputing ████████░░ 4/6 · ~12 min". Klick öffnet die Details
  // (alle Meldungen, Fortschritt, Abbrechen/Pause/Weiter). Alles per createElement/textContent, nie innerHTML.
  // Phosphor-Namen statt Emoji (Zieldatei 55.7). Das Emoji, das das Backend in `icon` mitschickt, gilt nicht mehr.
  const ICONS = {
    learn: "graduation-cap", research: "magnifying-glass", codegen: "code", self_develop: "wrench",
    challenge: "barbell", deep: "brain", image_gen: "palette", vision: "eye", file_analysis: "file-text",
    projection: "monitor", indexing: "folders",
  };
  const STATUS_TEXT = {
    running: "läuft", paused: "pausiert", blocked: "blockiert", completed: "fertig", failed: "fehlgeschlagen",
    cancelled: "abgebrochen",
  };
  const WAITING = ["paused", "blocked"]; // aktiv, aber ohne Restzeit
  const BAR_WIDTH = 10;

  function isProgress(value) {
    return typeof value === "number" && Number.isFinite(value);
  }

  function clamp01(value) {
    return Math.max(0, Math.min(1, value));
  }

  // "████████░░" — null bei unbestimmtem Fortschritt (der Worker kennt keinen Anteil)
  function bar(progress, width) {
    const size = width || BAR_WIDTH;
    if (!isProgress(progress)) return null;
    const filled = Math.round(clamp01(progress) * size);
    return "█".repeat(filled) + "░".repeat(size - filled);
  }

  // "~12 min" / "<1 min" / "" (ohne Schätzung oder fertig)
  function etaLabel(iso, nowMs) {
    if (typeof iso !== "string" || !iso) return "";
    const target = Date.parse(iso);
    if (!Number.isFinite(target)) return "";
    const minutes = (target - (typeof nowMs === "number" ? nowMs : Date.now())) / 60000;
    if (minutes <= 0) return "";
    if (minutes < 1) return "<1 min";
    return `~${Math.round(minutes)} min`;
  }

  // "Unterthema 4 von 6: Quantenverschränkung" -> "4/6"; sonst der Schritt selbst (gekürzt)
  function stepShort(step) {
    if (typeof step !== "string" || !step.trim()) return "";
    const match = step.match(/(\d+)\s*(?:von|of|\/)\s*(\d+)/i);
    if (match) return `${match[1]}/${match[2]}`;
    const text = step.trim();
    return text.length > 42 ? `${text.slice(0, 41)}…` : text;
  }

  function format(task, nowMs) {
    if (!task || typeof task !== "object") return null;
    const status = typeof task.status === "string" ? task.status : "running";
    const description = typeof task.description === "string" && task.description ? task.description : (task.type_label || "Aufgabe");
    const active = status === "running" || WAITING.includes(status);
    const time = WAITING.includes(status) ? STATUS_TEXT[status] : active ? etaLabel(task.estimated_completion, nowMs) : STATUS_TEXT[status] || "";
    const progress = isProgress(task.progress) ? clamp01(task.progress) : null;
    return {
      id: typeof task.task_id === "string" ? task.task_id : "",
      icon: ICONS[task.task_type] || "gear",
      label: description,
      bar: bar(progress),
      progress,
      step: stepShort(task.current_step),
      time,
      status,
      active,
    };
  }

  // Eine Zeile als Text (Ambient Display, Tests): "Lernen: Quantencomputing ████████░░ 4/6 · ~12 min"
  function line(task, nowMs) {
    const f = format(task, nowMs);
    if (!f) return "";
    const parts = [f.label];
    if (f.bar) parts.push(f.bar);
    const tail = [f.step, f.time].filter(Boolean).join(" · ");
    if (tail) parts.push(tail);
    return parts.join(" ");
  }

  function el(doc, tag, className, text) {
    const node = doc.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function iconNode(doc, className, name) {
    const wrap = el(doc, "span", className);
    const icon = Icons && Icons.svg(doc, name, { size: 14 });
    if (icon) wrap.appendChild(icon);
    return wrap;
  }

  function progressNode(doc, progress) {
    const track = el(doc, "div", "task-track");
    const fill = el(doc, "div", isProgress(progress) ? "task-fill" : "task-fill indeterminate");
    if (isProgress(progress)) fill.style.width = `${Math.round(clamp01(progress) * 100)}%`;
    track.appendChild(fill);
    return track;
  }

  // Leiste: unsichtbar ohne Aufgaben, blendet sanft ein (CSS .visible), neueste oben. handlers.onOpen(task_id).
  function render(container, tasks, handlers, nowMs) {
    if (!container) return;
    const doc = container.ownerDocument;
    const list = Array.isArray(tasks) ? tasks.filter((t) => t && typeof t === "object") : [];
    while (container.firstChild) container.removeChild(container.firstChild);
    if (!list.length) {
      container.classList.remove("visible");
      setTimeout(() => {
        if (!container.classList.contains("visible")) container.hidden = true;
      }, 450);
      return;
    }
    for (const task of list) {
      const f = format(task, nowMs);
      const row = el(doc, "button", `task-row ${f.status}`);
      row.type = "button";
      row.title = "Details anzeigen";
      row.dataset.taskId = f.id;
      row.appendChild(iconNode(doc, "task-icon", f.icon));
      row.appendChild(el(doc, "span", "task-label", f.label));
      row.appendChild(progressNode(doc, f.progress));
      row.appendChild(el(doc, "span", "task-step", f.step));
      row.appendChild(el(doc, "span", "task-time", f.time));
      row.addEventListener("click", () => handlers && handlers.onOpen && handlers.onOpen(f.id));
      container.appendChild(row);
    }
    container.hidden = false;
    const show = () => container.classList.add("visible");
    if (typeof requestAnimationFrame === "function") requestAnimationFrame(show);
    else show();
  }

  function clockTime(iso) {
    const ms = Date.parse(iso || "");
    if (!Number.isFinite(ms)) return "";
    const d = new Date(ms);
    return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  }

  // Details-Fenster: alle Meldungen, Fortschritt, Abbrechen/Pause/Weiter/Wiederholen, Frage mit Antwortfeld.
  // handlers.onCancel/onPause/onResume/onRetry/onAnswer/onClose
  function renderDetails(panel, task, handlers, nowMs) {
    if (!panel) return;
    const doc = panel.ownerDocument;
    while (panel.firstChild) panel.removeChild(panel.firstChild);
    const f = format(task, nowMs);
    if (!f) {
      panel.hidden = true;
      return;
    }
    const head = el(doc, "div", "td-head");
    const title = iconNode(doc, "td-title", f.icon);
    title.appendChild(el(doc, "span", "", f.label));
    head.appendChild(title);
    const close = el(doc, "button", "td-close", "✕");
    close.type = "button";
    close.setAttribute("aria-label", "Details schließen");
    close.addEventListener("click", () => handlers && handlers.onClose && handlers.onClose());
    head.appendChild(close);
    panel.appendChild(head);

    const meta = [STATUS_TEXT[f.status] || f.status];
    if (f.progress !== null) meta.push(`${Math.round(f.progress * 100)} %`);
    const attempts = Number(task.max_attempts) || 1; // Wiederholen nach Regel (27.4)
    if (attempts > 1) meta.push(`Versuch ${Math.max(1, Number(task.attempt) || 1)} von ${attempts}`);
    const started = clockTime(task.started_at);
    if (started) meta.push(`seit ${started}`);
    if (f.active && f.time && !WAITING.includes(f.status)) meta.push(`noch ${f.time.replace("~", "etwa ")}`);
    // Kosten je Aufgabe (Zieldatei 27.4): nur wenn die Aufgabe ein Modell gerufen hat
    const tokens = Number(task.tokens) || 0;
    if (tokens > 0) {
      meta.push(`${tokens.toLocaleString("de-DE")} Tokens`);
      const cost = Number(task.cost_usd) || 0;
      meta.push(cost > 0 ? `${cost.toFixed(4).replace(".", ",")} $` : "kostenlos");
    }
    panel.appendChild(el(doc, "div", "td-meta", meta.join(" · ")));
    panel.appendChild(progressNode(doc, f.progress));
    if (typeof task.current_step === "string" && task.current_step) {
      panel.appendChild(el(doc, "div", "td-step", task.current_step));
    }
    if (f.status === "blocked" && typeof task.blocked_reason === "string" && task.blocked_reason) {
      panel.appendChild(el(doc, "div", "td-step td-blocked", `Wartet: ${task.blocked_reason}`));
    }
    // Beteiligte Agenten und Modelle (Zieldatei 27.4)
    const agents = Array.isArray(task.agents) ? task.agents.filter((a) => typeof a === "string" && a) : [];
    if (agents.length) panel.appendChild(el(doc, "div", "td-step td-agents", `Beteiligt: ${agents.join(", ")}`));
    if (typeof task.error === "string" && task.error) panel.appendChild(el(doc, "div", "td-error", task.error));
    if (typeof task.next_step === "string" && task.next_step) panel.appendChild(el(doc, "div", "td-step td-next", task.next_step));
    // Wartepunkt „fehlende Information“ (27.4): Frage mit Antwortfeld; der Entwurf überlebt das Neuzeichnen alle 2 s
    const draft = panel.answerInput && panel.answerInput.dataset.taskId === f.id ? panel.answerInput.value || "" : "";
    panel.answerInput = null;
    if (f.status === "blocked" && typeof task.question === "string" && task.question) {
      const box = el(doc, "div", "td-question");
      box.appendChild(el(doc, "div", "td-step td-ask", task.question));
      const input = el(doc, "input", "td-answer");
      input.type = "text";
      input.maxLength = 500;
      input.value = draft;
      input.dataset.taskId = f.id;
      input.setAttribute("aria-label", "Antwort an Trinity");
      const answer = el(doc, "button", "action-btn", "Antworten");
      answer.type = "button";
      const submit = () => {
        const text = String(input.value || "").trim();
        if (text && handlers && handlers.onAnswer) handlers.onAnswer(f.id, text);
      };
      answer.addEventListener("click", submit);
      input.addEventListener("keydown", (event) => event && event.key === "Enter" && submit());
      box.appendChild(input);
      box.appendChild(answer);
      panel.appendChild(box);
      panel.answerInput = input;
    }

    const updates = Array.isArray(task.updates) ? task.updates : [];
    const log = el(doc, "ol", "td-updates");
    for (const update of updates.slice().reverse()) {
      if (!update || typeof update.message !== "string") continue;
      const item = el(doc, "li", update.milestone ? "td-update milestone" : "td-update");
      item.appendChild(el(doc, "span", "td-when", clockTime(update.at)));
      item.appendChild(el(doc, "span", "td-text", update.message));
      log.appendChild(item);
    }
    if (!log.childElementCount) log.appendChild(el(doc, "li", "td-update empty", "Noch keine Meldungen."));
    panel.appendChild(log);

    const actions = el(doc, "div", "td-actions");
    if (f.status === "paused") {
      const resume = el(doc, "button", "action-btn", "Weiter");
      resume.type = "button";
      resume.addEventListener("click", () => handlers && handlers.onResume && handlers.onResume(f.id));
      actions.appendChild(resume);
    } else if (f.active && task.pausable) {
      const pause = el(doc, "button", "action-btn", "Pause");
      pause.type = "button";
      pause.addEventListener("click", () => handlers && handlers.onPause && handlers.onPause(f.id));
      actions.appendChild(pause);
    }
    if (f.active && task.cancellable) {
      const cancel = el(doc, "button", "action-btn danger", "Abbrechen");
      cancel.type = "button";
      cancel.addEventListener("click", () => handlers && handlers.onCancel && handlers.onCancel(f.id));
      actions.appendChild(cancel);
    }
    if (!f.active && task.retryable) {
      const retry = el(doc, "button", "action-btn", "Wiederholen");
      retry.type = "button";
      retry.addEventListener("click", () => handlers && handlers.onRetry && handlers.onRetry(f.id));
      actions.appendChild(retry);
    }
    if (actions.childElementCount) panel.appendChild(actions);
    panel.hidden = false;
  }

  return { ICONS, bar, etaLabel, stepShort, format, line, render, renderDetails };
});
