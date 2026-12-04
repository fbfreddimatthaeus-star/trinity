(function (root, factory) {
  // Läuft im Browser (window.TrinityInbox) und in Node (electron/test/inbox.test.js).
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.TrinityInbox = factory();
  }
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";
  // HUD Nocturne (2026-11-16, Schritt H4): eine Inbox für alles, was gerade auf dich wartet (Zieldatei v6.0 21.2).
  // Sie sammelt nur, was das Backend ohnehin schickt: Meldungen mit Ja/Nein, Ziel-Vorschläge, pausierte oder
  // fehlgeschlagene Aufgaben und den offenen Self-Dev-Vorschlag. Eigene Ja/Nein-Knöpfe hat sie bewusst nicht:
  // „Öffnen“ führt an die Stelle, an der heute entschieden wird, damit es keinen zweiten Entscheidungsweg gibt.
  // Vorschlag c (2026-11-16): Workflows tragen ihren Kontext (Personal/Work); die Inbox zeigt nur den aktiven.
  // Alles andere gehört zu Personal. Die Hintergrund-Aufgabe eines Workflows erscheint nicht doppelt.
  const KIND_LABEL = { approval: "Freigabe", question: "Frage", task: "Aufgabe", blocker: "Blockiert" };
  const NOTICE_CHOICES = ["payment_decide", "budget_decide"];

  const str = (v) => (typeof v === "string" ? v : "");

  function goalItem(id, title, goalTitle) {
    return { id: `goal:${id}`, kind: "question", title: `Ziel-Vorschlag: ${str(title) || "ohne Titel"}`, detail: str(goalTitle), open: { panel: "goals" } };
  }

  function selfdevPendingItem(p) {
    const sid = str(p?.suggestion_id);
    if (!sid) return null;
    const title = str(p.title) || sid;
    const files = Array.isArray(p.target_files) ? p.target_files.join(", ") : "";
    return {
      id: `selfdev:${sid}`,
      kind: "approval",
      title: `Self-Dev Freigabe: ${title}`,
      detail: files ? `Ziel: ${files}` : "",
      open: { sec: "selfdev" },
      actions: [
        { label: "Freigeben…", kind: "approve", msg: { type: "selfdev_approve", suggestion_id: sid } },
        { label: "Ablehnen", kind: "reject", msg: { type: "selfdev_reject", suggestion_id: sid } },
      ],
    };
  }

  // Eine WS-Nachricht -> Änderung an der Inbox. `replace` = alle Einträge mit diesem Präfix ersetzen (Zustandslisten).
  function changes(data) {
    if (!data || typeof data !== "object") return null;
    switch (data.type) {
      case "system_notice": {
        const code = str(data.code);
        const asks = Array.isArray(data.choices) && data.choices.some((c) => c && NOTICE_CHOICES.includes(c.type));
        if (!code || !asks || !str(data.text)) return null;
        return { upsert: [{ id: `notice:${code}`, kind: "approval", title: data.text, open: { notice: code } }] };
      }
      case "system_notice_clear":
        return str(data.code) ? { remove: `notice:${data.code}` } : null;
      case "goal_proposal":
        return str(data.id) ? { upsert: [goalItem(data.id, data.title, data.goal_title)] } : null;
      case "goals_info": {
        const goals = Array.isArray(data.goals) ? data.goals : [];
        const items = goals.filter((g) => g && g.pending && str(g.pending.id)).map((g) => goalItem(g.pending.id, g.pending.title, g.title));
        return { replace: "goal:", upsert: items };
      }
      case "task_update": {
        const tasks = Array.isArray(data.tasks) ? data.tasks : [];
        const items = tasks.filter((t) => t && str(t.task_id) && !t.workflow && (t.status === "failed" || t.status === "paused")).map((t) => ({
          id: `task:${t.task_id}`, kind: t.status === "failed" ? "blocker" : "task",
          title: `${t.status === "failed" ? "Fehlgeschlagen" : "Pausiert"}: ${str(t.description) || "Aufgabe"}`, open: { task: t.task_id },
        }));
        return { replace: "task:", upsert: items };
      }
      case "selfdev_approval_pending": {
        const item = selfdevPendingItem(data);
        return item ? { upsert: [item] } : null;
      }
      case "selfdev_pending_list": {
        const list = Array.isArray(data.items) ? data.items.map(selfdevPendingItem).filter(Boolean) : [];
        return { replace: "selfdev:", upsert: list };
      }
      case "selfdev_approval_resolved":
        return str(data.suggestion_id) ? { remove: `selfdev:${data.suggestion_id}` } : null;
      case "selfdev_decision_result":
        if (Array.isArray(data.items)) {
          return { replace: "selfdev:", upsert: data.items.map(selfdevPendingItem).filter(Boolean) };
        }
        return data.ok && str(data.suggestion_id) ? { remove: `selfdev:${data.suggestion_id}` } : null;
      case "dashboard_data": {
        // shortcut: erkennt den offenen Vorschlag am Kartentitel aus main.py (_send_dashboard_data); ein Status-Feld
        // in der Karte wäre robuster, sobald das Backend eins mitschickt.
        const cards = Array.isArray(data.relevant_now) ? data.relevant_now : [];
        const card = cards.find((c) => c && String(c.tag).toLowerCase() === "self-dev" && c.title === "Vorschlag wartet");
        const items = card ? [{ id: "selfdev:open", kind: "approval", title: `Self-Dev: ${str(card.desc) || "Vorschlag wartet"}`, open: { sec: "selfdev" } }] : [];
        return { replace: "selfdev:open", upsert: items };
      }
      case "workflows_info": {
        const list = Array.isArray(data.items) ? data.items : [];
        const items = list.filter((w) => w && str(w.id) && (w.status === "review" || w.status === "blocked")).map((w) => ({
          id: `wf:${w.id}`, kind: w.status === "review" ? "approval" : "blocker", ctx: w.context === "work" ? "work" : "personal",
          title: w.status === "review" ? `Prüfen: ${str(w.title)}` : `Blockiert: ${str(w.title)}${w.reason ? ` — ${w.reason}` : ""}`,
          open: { panel: "workflows" },
        }));
        return { replace: "wf:", upsert: items };
      }
      default:
        return null;
    }
  }

  function create(root, { countEl, onOpen, onAction, doc } = {}) {
    const d = doc || (typeof document !== "undefined" ? document : null);
    const items = new Map();
    let ctx = "personal";

    function el(tag, cls, text) {
      const n = d.createElement(tag);
      if (cls) n.className = cls;
      if (text) n.textContent = text;
      return n;
    }

    function row(item) {
      if (Array.isArray(item.actions) && item.actions.length) {
        const box = el("div", `ib-item ${item.kind} ib-with-actions`);
        const head = el("button", "ib-head");
        head.type = "button";
        head.appendChild(el("span", "ib-kind", KIND_LABEL[item.kind] || item.kind));
        const text = el("span", "ib-text", item.title);
        if (item.detail) text.title = item.detail;
        head.appendChild(text);
        head.addEventListener("click", () => onOpen?.(item.open || {}, item));
        box.appendChild(head);
        const bar = el("div", "ib-actions");
        for (const act of item.actions) {
          const b = el("button", `ib-act ${act.kind || ""}`, act.label);
          b.type = "button";
          b.addEventListener("click", (ev) => {
            ev.stopPropagation();
            onAction?.(act.msg, item);
          });
          bar.appendChild(b);
        }
        box.appendChild(bar);
        return box;
      }
      const n = el("button", `ib-item ${item.kind}`);
      n.type = "button";
      n.appendChild(el("span", "ib-kind", KIND_LABEL[item.kind] || item.kind));
      const text = el("span", "ib-text", item.title);
      if (item.detail) text.title = item.detail;
      n.appendChild(text);
      n.addEventListener("click", () => onOpen?.(item.open || {}, item));
      return n;
    }

    function render() {
      if (!root || !d) return;
      while (root.firstChild) root.removeChild(root.firstChild);
      const list = [...items.values()].filter((i) => i.ctx === ctx);
      root.appendChild(el("div", "ib-group meta", ctx === "work" ? "Work" : "Privat"));
      if (!list.length) root.appendChild(el("div", "rr-empty", "Nichts offen."));
      for (const item of list) root.appendChild(row(item));
      for (const counter of [].concat(countEl || [])) {   // ein Zähler oder mehrere (Topbar, Produktreife Schritt 2)
        if (!counter) continue;
        counter.textContent = list.length ? String(list.length) : "";
        counter.classList?.toggle("hot", list.some((i) => i.kind === "approval"));
      }
    }

    function apply(change) {
      if (!change) return false;
      if (change.remove) items.delete(change.remove);
      if (change.replace) for (const id of [...items.keys()]) if (id.startsWith(change.replace)) items.delete(id);
      for (const item of change.upsert || []) items.set(item.id, { ...item, ctx: item.ctx === "work" ? "work" : "personal" });
      render();
      return true;
    }

    render();
    return {
      onMessage: (data) => apply(changes(data)),
      upsert: (item) => apply({ upsert: [item] }),
      remove: (id) => apply({ remove: id }),
      setContext(next) { ctx = next === "work" ? "work" : "personal"; render(); },
      items: () => [...items.values()],
    };
  }

  return { create, changes, KIND_LABEL };
});
