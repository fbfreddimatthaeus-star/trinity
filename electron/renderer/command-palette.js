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

  function create({ doc, dialog, input, list, opener, entries } = {}) {
    const d = doc || (typeof document !== "undefined" ? document : null);
    if (!d || !dialog || !input || !list) return { open() {}, close() {}, toggle() {}, isOpen: () => false };
    let pool = [];
    let shown = [];
    let active = 0;
    let returnFocus = null;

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
        if (entry.group) li.appendChild(el("span", "cmdk-group meta", entry.group));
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

    function update() {
      shown = filter(pool, input.value);
      active = 0;
      render();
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
      update();
      input.focus();
    }

    function close() {
      if (!isOpen()) return;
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

    input.addEventListener("input", update);
    input.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation(); // sonst schließt dieselbe Taste auch ein offenes Seiten-Panel
        close();
      } else if (e.key === "Enter") {
        e.preventDefault();
        run(active);
      } else if (e.key === "Tab") {
        e.preventDefault(); // das Suchfeld ist das einzige Bedienelement im Dialog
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

    return { open, close, toggle: () => (isOpen() ? close() : open()), isOpen };
  }

  return { filter, move, railEntries, create };
});
