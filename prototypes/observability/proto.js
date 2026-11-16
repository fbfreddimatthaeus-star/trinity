(function (root, factory) {
  // Läuft im Browser (window.PROTO, startet sich über <body data-app>) und in Node (prototype-observability.test.js).
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else {
    root.PROTO = api;
    const app = root.document && root.document.body && root.document.body.dataset.app;
    if (app && root.PROTO_DATA) api.boot(root.document, root, app, root.PROTO_DATA);
  }
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";
  // Observability-Prototyp (Zieldatei v6.0 14.4, Schritt Z3). Baut jede Seite aus mock-data.js.
  // Nur createElement/textContent (kein HTML aus Strings), kein Netz, kein Speicher. Alle Knöpfe für echte
  // Aktionen sind gesperrt; klickbar sind nur Navigation, Abteilungs-Umschalter und Audit-Filter.

  const LOCKED = "Mock: im Prototyp gesperrt. Im echten System nur mit Berechtigung und Freigabe.";

  function el(doc, tag, cls, text) {
    const n = doc.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null && text !== "") n.textContent = String(text);
    return n;
  }

  function clear(n) {
    while (n.firstChild) n.removeChild(n.firstChild);
  }

  function card(doc, title, extra) {
    const box = el(doc, "section", "block" + (extra ? ` ${extra}` : ""));
    if (title) box.appendChild(el(doc, "h3", "", title));
    return box;
  }

  function tag(doc, text, state) {
    return el(doc, "span", "tag" + (state ? ` ${state}` : ""), text);
  }

  // Audit: jede gewählte Spalte muss genau passen, "" heißt alle.
  function filterRows(rows, cols, chosen) {
    return rows.filter((r) => Object.keys(chosen).every((col) => !chosen[col] || r[cols.indexOf(col)] === chosen[col]));
  }

  function actions(doc, list) {
    const box = el(doc, "div", "actions");
    for (const label of list) {
      const b = el(doc, "button", "", label);
      b.type = "button";
      b.disabled = true;
      b.title = LOCKED;
      box.appendChild(b);
    }
    box.appendChild(el(doc, "span", "why", "gesperrt (Mock)"));
    return box;
  }

  function tableEl(doc, cols, rows) {
    const wrap = el(doc, "div", "table-wrap");
    const table = el(doc, "table");
    const head = el(doc, "thead");
    const tr = el(doc, "tr");
    for (const c of cols) {
      const th = el(doc, "th", "", c);
      th.setAttribute("scope", "col");
      tr.appendChild(th);
    }
    head.appendChild(tr);
    const body = el(doc, "tbody");
    fillBody(doc, body, rows);
    table.appendChild(head);
    table.appendChild(body);
    wrap.appendChild(table);
    return { wrap, body };
  }

  function fillBody(doc, body, rows) {
    clear(body);
    for (const r of rows) {
      const tr = el(doc, "tr");
      for (const cell of r) tr.appendChild(el(doc, "td", "", cell));
      body.appendChild(tr);
    }
  }

  const RENDER = {
    metrics(doc, b) {
      const box = card(doc, b.title);
      const grid = el(doc, "div", "metrics");
      for (const it of b.items) {
        const c = el(doc, "div", "metric" + (it.state ? ` ${it.state}` : ""));
        c.appendChild(el(doc, "div", "label", it.label));
        c.appendChild(el(doc, "div", "value", it.value));
        const dl = el(doc, "dl");
        for (const [k, v] of [["Definition", it.def], ["Quelle", it.source], ["Zeitraum", it.period], ["Unsicherheit", it.uncertainty]]) {
          dl.appendChild(el(doc, "dt", "", k));
          dl.appendChild(el(doc, "dd", "", v));
        }
        c.appendChild(dl);
        grid.appendChild(c);
      }
      box.appendChild(grid);
      return box;
    },

    table(doc, b) {
      const box = card(doc, b.title, b.tone);
      box.appendChild(tableEl(doc, b.cols, b.rows).wrap);
      return box;
    },

    list(doc, b) {
      const box = card(doc, b.title, b.tone);
      const ul = el(doc, "ul", "items");
      for (const it of b.items) {
        const li = el(doc, "li");
        const text = el(doc, "span", "", it.text);
        if (it.depth) text.style.paddingLeft = `${it.depth * 18}px`;
        li.appendChild(text);
        if (it.tag) li.appendChild(tag(doc, it.tag, it.state));
        ul.appendChild(li);
      }
      box.appendChild(ul);
      return box;
    },

    detail(doc, b) {
      const box = card(doc, b.title);
      const dl = el(doc, "dl", "fields");
      for (const [k, v] of b.fields) {
        dl.appendChild(el(doc, "dt", "", k));
        dl.appendChild(el(doc, "dd", "", v));
      }
      box.appendChild(dl);
      if (b.history) {
        box.appendChild(el(doc, "h3", "", "Statushistorie"));
        const ol = el(doc, "ol", "history");
        for (const [at, what] of b.history) {
          const li = el(doc, "li");
          li.appendChild(el(doc, "span", "at", at));
          li.appendChild(el(doc, "span", "", what));
          ol.appendChild(li);
        }
        box.appendChild(ol);
      }
      return box;
    },

    trace(doc, b) {
      const box = card(doc, b.title);
      const ol = el(doc, "ol", "trace");
      for (const s of b.steps) {
        const li = el(doc, "li");
        const main = el(doc, "div");
        if (s.depth) main.style.paddingLeft = `${s.depth * 20}px`;
        main.appendChild(el(doc, "span", "actor", s.actor));
        main.appendChild(el(doc, "span", "what", s.what));
        main.appendChild(el(doc, "span", "redacted", "[Inhalt redigiert]"));
        if (s.status !== "ok") main.appendChild(tag(doc, s.status, "err"));
        li.appendChild(main);
        li.appendChild(el(doc, "span", "num", s.at));
        li.appendChild(el(doc, "span", "num", s.dur));
        ol.appendChild(li);
      }
      box.appendChild(ol);
      return box;
    },

    audit(doc, b) {
      const box = card(doc, b.title);
      const chosen = {};
      const filters = el(doc, "div", "filters");
      const count = el(doc, "div", "count");
      count.setAttribute("aria-live", "polite");
      const { wrap, body } = tableEl(doc, b.cols, b.rows);
      const update = () => {
        const rows = filterRows(b.rows, b.cols, chosen);
        fillBody(doc, body, rows);
        count.textContent = `${rows.length} von ${b.rows.length} Einträgen`;
      };
      for (const col of b.filters) {
        chosen[col] = "";
        const label = el(doc, "label", "", col);
        const sel = el(doc, "select");
        const values = [...new Set(b.rows.map((r) => r[b.cols.indexOf(col)]))].sort();
        for (const v of ["", ...values]) {
          const o = el(doc, "option", "", v || "alle");
          o.value = v;
          sel.appendChild(o);
        }
        sel.addEventListener("change", () => {
          chosen[col] = sel.value;
          update();
        });
        label.appendChild(sel);
        filters.appendChild(label);
      }
      box.appendChild(filters);
      box.appendChild(count);
      box.appendChild(wrap);
      update();
      return box;
    },

    switch(doc, b) {
      const box = el(doc, "div", "switch");
      const seg = el(doc, "div", "seg");
      seg.setAttribute("role", "group");
      seg.setAttribute("aria-label", b.label);
      const pane = el(doc, "div");
      const buttons = b.options.map((opt, i) => {
        const btn = el(doc, "button", "", opt.name);
        btn.type = "button";
        btn.addEventListener("click", () => show(i));
        seg.appendChild(btn);
        return btn;
      });
      function show(i) {
        buttons.forEach((btn, j) => btn.setAttribute("aria-pressed", String(i === j)));
        clear(pane);
        for (const inner of b.options[i].blocks) pane.appendChild(block(doc, inner));
      }
      box.appendChild(seg);
      box.appendChild(pane);
      show(0);
      return box;
    },

    columns(doc, b) {
      const box = el(doc, "div", "columns");
      for (const inner of b.blocks) box.appendChild(block(doc, inner));
      return box;
    },

    note(doc, b) {
      return el(doc, "p", "note", b.text);
    },
  };

  function block(doc, b) {
    const render = RENDER[b.type];
    if (!render) throw new Error(`unbekannter Block: ${b.type}`);
    const node = render(doc, b);
    if (b.actions) node.appendChild(actions(doc, b.actions));
    return node;
  }

  function renderSection(doc, main, sec) {
    clear(main);
    const head = el(doc, "header", "sec-head");
    head.appendChild(el(doc, "h2", "", sec.title));
    if (sec.intro) head.appendChild(el(doc, "p", "", sec.intro));
    main.appendChild(head);
    for (const b of sec.blocks) main.appendChild(block(doc, b));
  }

  const OTHER = { private: ["enterprise.html", "Zur Enterprise-Ansicht"], enterprise: ["private.html", "Zur Private-Ansicht"] };

  function renderNav(doc, nav, app, appKey, current) {
    clear(nav);
    const head = el(doc, "div", "nav-head");
    head.appendChild(el(doc, "h1", "", app.title));
    head.appendChild(el(doc, "p", "", app.sub));
    nav.appendChild(head);
    for (const key of Object.keys(app.sections)) {
      const a = el(doc, "a", "", app.sections[key].title);
      a.setAttribute("href", `#${key}`);
      if (key === current) a.setAttribute("aria-current", "page");
      nav.appendChild(a);
    }
    const foot = el(doc, "div", "switch-app");
    const other = OTHER[appKey];
    if (other) {
      const a = el(doc, "a", "", other[1]);
      a.setAttribute("href", other[0]);
      foot.appendChild(a);
    }
    const start = el(doc, "a", "", "Start");
    start.setAttribute("href", "index.html");
    foot.appendChild(start);
    nav.appendChild(foot);
  }

  function boot(doc, win, appKey, data) {
    const app = data[appKey];
    const nav = doc.getElementById("nav");
    const main = doc.getElementById("main");
    if (!app || !nav || !main) return;
    const keys = Object.keys(app.sections);
    function show(moveFocus) {
      const want = String(win.location.hash || "").slice(1);
      const key = keys.includes(want) ? want : keys[0];
      renderNav(doc, nav, app, appKey, key);
      renderSection(doc, main, app.sections[key]);
      doc.title = `${app.sections[key].title} · ${app.title} (Mock)`;
      if (moveFocus && main.focus) main.focus();
    }
    win.addEventListener("hashchange", () => show(true));
    show(false);
  }

  return { filterRows, block, renderSection, renderNav, boot, RENDER };
});
