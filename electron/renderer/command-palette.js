(function (root, factory) {
  // Läuft im Browser (window.TrinityPalette) und in Node (electron/test/command-palette.test.js).
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.TrinityPalette = api;
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";
  // HUD Nocturne (2026-11-16, Schritt H5): Befehlspalette mit Strg+K. Sie erfindet keine eigenen Wege:
  // Bereiche und Panels kommen aus den Knöpfen der linken Leiste (ausführen = denselben Knopf klicken),
  // dazu ein paar Aktionen, die app.js mitgibt. Tippen filtert, ↑/↓ wählt, Enter führt aus, Esc schließt.

  // klein, ohne Akzente: „Übersicht“ findet man auch mit „ubersicht“
  const norm = (s) => String(s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");

  // Jedes Suchwort muss in Bereich, Name oder Stichwörtern stehen; die Reihenfolge der Einträge bleibt.
  function filter(entries, query) {
    const words = norm(query).split(/\s+/).filter(Boolean);
    return entries.filter((e) => {
      const hay = norm(`${e.group} ${e.label} ${e.keywords || ""}`);
      return words.every((w) => hay.includes(w));
    });
  }

  // ↑/↓ wandern im Kreis. -1 = die Taste gehört nicht der Liste.
  function move(count, index, key) {
    if (!count) return -1;
    if (key === "ArrowDown") return (index + 1) % count;
    if (key === "ArrowUp") return (index - 1 + count) % count;
    return -1;
  }

  // Produktreife Schritt 5b (Zieldatei 46.3, 53.5, PROTOTYP hinter ui.navigation_v2): Suche über die Quellen.
  // Die Palette fragt nicht selbst: app.js gibt `search.query` (schickt search_query) und `search.open` mit.
  // Arten nach 53.5: Navigation und Aktion liefert die Palette, Objekt und Dokument das Backend.
  const LOCAL_KINDS = ["Navigation", "Aktion"];
  const DAY_MS = 86400000;

  // Zeitraum in Tagen -> frühestes Datum (JJJJ-MM-TT); 0 oder leer = ohne Grenze
  function dateFrom(days, now = Date.now()) {
    const n = Number(days);
    return n > 0 ? new Date(now - n * DAY_MS).toISOString().slice(0, 10) : "";
  }

  // search_results -> Einträge (nur die gewählte Art); Herkunft und Datum stehen in der Meta-Zeile
  function remoteEntries(data, kind = "") {
    const out = [];
    for (const g of data?.groups || []) {
      for (const hit of g.hits || []) {
        if (kind && hit.kind !== kind) continue;
        const origin = hit.origin && hit.origin !== hit.category ? hit.origin : "";
        out.push({
          group: g.category, label: hit.title, kind: hit.kind, snippet: hit.snippet || "", target: hit.target,
          meta: [hit.category, origin, hit.date, hit.status].filter(Boolean).join(" · "),
        });
      }
    }
    return out;
  }

  // Statuszeile: „Keine Treffer“ und „nicht verfügbar“ bleiben getrennt (53.5), dazu der Kontext der Suche
  function statusText(data) {
    if (!data) return "";
    if (data.message) return data.message;
    const groups = data.groups || [];
    const empty = groups.filter((g) => g.status === "empty").map((g) => g.category);
    const off = groups.filter((g) => g.status === "unavailable").map((g) => `${g.category} (${g.reason})`);
    return [
      data.context_label ? `Kontext ${data.context_label}` : "",
      empty.length ? `Keine Treffer in: ${empty.join(", ")}` : "",
      off.length ? `Nicht verfügbar: ${off.join(", ")}` : "",
    ].filter(Boolean).join(" · ");
  }

  // Knöpfe der linken Leiste -> Einträge; der Bereich ist die letzte Gruppen-Überschrift davor.
  function railEntries(rail) {
    if (!rail) return [];
    const out = [];
    let group = "";
    for (const el of rail.querySelectorAll(".rail-group, .rail-btn")) {
      if (el.classList.contains("rail-group")) {
        group = (el.textContent || "").trim();
        continue;
      }
      if (el.hidden || el.disabled) continue;
      const label = (el.getAttribute("title") || el.textContent || "").trim();
      if (label) out.push({ group, label, run: () => el.click() });
    }
    return out;
  }

  function create({ doc, dialog, input, list, opener, entries, search } = {}) {
    const d = doc || (typeof document !== "undefined" ? document : null);
    const noop = () => false;
    if (!d || !dialog || !input || !list) return { open() {}, close() {}, toggle() {}, isOpen: noop, setRemote: noop, setContext() {} };
    let pool = [];
    let shown = [];
    let active = 0;
    let returnFocus = null;
    // Suche (5b): seq macht jede ältere Antwort ungültig; ohne bekannten Kontext wird nichts gezeigt
    const s = search || null;
    let seq = 0;
    let context = "";
    let remote = [];
    let timer = null;
    const searchOn = () => !!(s && (typeof s.enabled === "function" ? s.enabled() : s.enabled));
    const kindFilter = () => (searchOn() && s.kind?.value) || "";

    const isOpen = () => !dialog.hidden;

    function el(tag, cls, text) {
      const n = d.createElement(tag);
      n.className = cls;
      if (text) n.textContent = text;
      return n;
    }

    function render() {
      while (list.firstChild) list.removeChild(list.firstChild);
      shown.forEach((entry, i) => {
        const li = el("li", "cmdk-item");
        li.id = `cmdk-opt-${i}`;
        li.setAttribute("role", "option");
        li.setAttribute("aria-selected", String(i === active));
        li.appendChild(el("span", "cmdk-label", entry.label));
        if (searchOn()) li.appendChild(el("span", "cmdk-kind meta", entry.kind || "Navigation"));
        if (entry.meta || entry.group) li.appendChild(el("span", "cmdk-group meta", entry.meta || entry.group));
        if (entry.snippet) li.setAttribute("title", entry.snippet);
        li.addEventListener("mousedown", (e) => e.preventDefault()); // Fokus bleibt im Suchfeld
        li.addEventListener("click", () => run(i));
        list.appendChild(li);
      });
      if (shown.length) {
        input.setAttribute("aria-activedescendant", `cmdk-opt-${active}`);
        list.children[active]?.scrollIntoView?.({ block: "nearest" });
      } else {
        input.removeAttribute("aria-activedescendant");
        list.appendChild(el("li", "cmdk-empty", "Kein Treffer."));
      }
    }

    function update(keepActive = false) {
      const kind = kindFilter();
      const local = kind && !LOCAL_KINDS.includes(kind) ? [] : filter(pool, input.value);
      shown = [...local.filter((e) => !kind || (e.kind || "Navigation") === kind), ...remote];
      active = keepActive ? Math.max(0, Math.min(active, shown.length - 1)) : 0;
      render();
    }

    function setStatus(text) {
      if (!s?.status) return;
      s.status.textContent = text;
      s.status.hidden = !text;
    }

    // Eingabe oder Filter geändert: alte Treffer weg, nach einer kurzen Pause neu fragen
    function refresh() {
      remote = [];
      clearTimeout(timer);
      seq += 1;
      update();
      const query = input.value.trim();
      if (!searchOn() || query.length < 2 || LOCAL_KINDS.includes(kindFilter())) return setStatus("");
      setStatus("Suche …");
      const mine = seq;
      timer = setTimeout(() => {
        try {
          s.query({ seq: mine, query, sources: s.source?.value ? [s.source.value] : [], date_from: dateFrom(s.range?.value) });
        } catch (err) {
          console.error(err);
        }
      }, s.delay ?? 250);
    }

    // Antwort des Backends: nur die zur letzten Anfrage und zum angezeigten Kontext
    function setRemote(data) {
      if (!searchOn() || !isOpen() || data?.seq !== seq || !context || data.context !== context) return false;
      remote = remoteEntries(data, kindFilter()).map((e) => ({ ...e, run: () => s.open?.(e.target) }));
      setStatus(statusText(data));
      update(true);
      return true;
    }

    // Kontextwechsel: Treffer des alten Kontexts verschwinden sofort, laufende Antworten verfallen
    function setContext(ctx) {
      if ((ctx || "") === context) return;
      context = ctx || "";
      if (isOpen()) refresh();
      else seq += 1;
    }

    function open() {
      if (isOpen()) return;
      returnFocus = d.activeElement;
      try {
        pool = typeof entries === "function" ? entries() : [];
      } catch (err) {
        console.error(err);
        pool = [];
      }
      input.value = "";
      dialog.hidden = false;
      opener?.setAttribute("aria-expanded", "true");
      remote = [];
      setStatus("");
      update();
      input.focus();
    }

    function close() {
      if (!isOpen()) return;
      clearTimeout(timer);
      seq += 1;
      remote = [];
      dialog.hidden = true;
      opener?.setAttribute("aria-expanded", "false");
      returnFocus?.focus?.();
      returnFocus = null;
    }

    // Erst schließen (Fokus zurück), dann ausführen: eine Aktion, die selbst den Fokus setzt, behält ihn.
    function run(i) {
      const entry = shown[i];
      if (!entry) return;
      close();
      try {
        entry.run();
      } catch (err) {
        console.error(err);
      }
    }

    input.addEventListener("input", refresh);
    // mit Suche: Tab wandert im Kreis durch Suchfeld und Filter, der Fokus bleibt im Dialog
    const focusables = () => [input, s?.kind, s?.range, s?.source].filter(Boolean);
    function cycle(e) {
      const all = focusables();
      const at = all.indexOf(d.activeElement);
      all[(at + (e.shiftKey ? -1 : 1) + all.length) % all.length].focus();
    }
    for (const sel of [s?.kind, s?.range, s?.source]) {
      sel?.addEventListener("change", () => { refresh(); });
      sel?.addEventListener("keydown", (e) => {
        if (e.key === "Escape") {
          e.preventDefault();
          e.stopPropagation();
          close();
        } else if (e.key === "Tab") {
          e.preventDefault();
          cycle(e);
        }
      });
    }
    input.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation(); // sonst schließt dieselbe Taste auch ein offenes Seiten-Panel
        close();
      } else if (e.key === "Enter") {
        e.preventDefault();
        run(active);
      } else if (e.key === "Tab") {
        e.preventDefault(); // ohne Suche ist das Suchfeld das einzige Bedienelement im Dialog
        if (searchOn()) cycle(e);
      } else {
        const next = move(shown.length, active, e.key);
        if (next < 0) return;
        e.preventDefault();
        active = next;
        render();
      }
    });
    dialog.addEventListener("click", (e) => {
      if (e.target === dialog) close(); // Klick neben die Box
    });
    opener?.addEventListener("click", () => (isOpen() ? close() : open()));
    d.addEventListener("keydown", (e) => {
      if (!(e.ctrlKey || e.metaKey) || e.altKey || e.shiftKey || String(e.key).toLowerCase() !== "k") return;
      e.preventDefault();
      if (isOpen()) close();
      else open();
    });

    return { open, close, toggle: () => (isOpen() ? close() : open()), isOpen, setRemote, setContext };
  }

  return { filter, move, railEntries, create, dateFrom, remoteEntries, statusText };
});
