// Sternensystem der Core-Ansicht (Dashboard-Redesign 2026-09-22) — Gehirn
// als Sonne im Zentrum, Hand/Stimme als Planeten, Satelliten = echte Dateien
// (aus dem WS-Broadcast `dashboard_data.project_map`, siehe backend/main.py
// _send_dashboard_data() + backend/services/project_map_service.py).
//
// Layout-Algorithmus (Ringe/Filamente/Staub/Sternenfeld) 1:1 aus dem
// Design-Canvas infos/dashboard-design/Core.dc.html portiert (dort als
// `Component.buildSystem()` in Canvas-eigener Syntax) — hier reines, von
// window.THREE/ForceGraph3D unabhängiges DOM/CSS, keine WebGL-Bibliothek
// nötig (der Canvas-Mockup war bereits reines 2D-CSS mit `transform:
// rotate()`, kein 3D-Raum wie builder-view.js).
//
// Die 15 Satelliten-POSITIONEN des Mockups sind als Konstante unten fest
// übernommen (identisches, von Hand kuratiertes Layout, wenn genau diese
// Dateien vorhanden sind). Taucht eine Datei auf, die NICHT im Mockup
// vorkam (neuer Service, config/dashboard_groups.json erweitert), bekommt
// sie eine deterministische Ausweich-Position in der Nähe ihres Hubs
// (seeded PRNG aus dem Dateinamen, Mindestabstand zu allen bestehenden
// Punkten) — das Sternensystem bleibt so für JEDE reale Dateiliste
// darstellbar, nicht nur für die 15 hart kodierten Namen.
window.TrinityStarSystem = (() => {
  const C = 340; // Canvas-Halbbreite (680px .system / 2), siehe index.html .system
  const MAX_RADIUS = 330; // wie im Mockup: Punkte jenseits davon wirken abgeschnitten

  // Hub-Positionen — Gehirn im Zentrum, Hand/Stimme symmetrisch versetzt,
  // exakt wie im Mockup (var G/H/S).
  const HUB_POS = { Gehirn: [0, 0], Hand: [176, 148], Stimme: [-166, 166] };
  const HUB_CLASS = { Gehirn: "hub-c", Hand: "hub-a", Stimme: "hub-a" };
  const SAT_CLASS = { Gehirn: "sat-c", Hand: "sat-a", Stimme: "sat-a" };
  const LINE_CLASS = { Gehirn: "c", Hand: "a", Stimme: "a" };

  // Handkuratierte Positionen aus dem Design-Canvas (Core.dc.html `sats`) —
  // Schlüssel ist der Dateiname (n.name aus dem Backend), nicht der Pfad,
  // damit ein Umzug in einen anderen Ordner die Position nicht verliert.
  const KNOWN_POSITIONS = {
    "orchestrator.py": [-103, -123],
    "model_router.py": [43, -159],
    "web_research_agent.py": [166, -166],
    "llm_service.py": [141, -51],
    "graph_state_service.py": [149, 13],
    "memory_service.py": [-141, -51],
    "memory/": [-158, 14],
    "codebase_rag.py": [-10, 120],
    "control_service.py": [236, 78],
    "windows_agent.py": [271, 168],
    "code_gen_service.py": [196, 238],
    "stt_service.py": [-126, 91],
    "wake_word.py": [-256, 156],
    "tts_service.py": [-206, 251],
    "telegram_service.py": [20, 250],
  };

  // Cross-Links aus dem Mockup (Beziehungen zwischen Modulen, rein
  // dekorativ) — werden nur gezeichnet, wenn BEIDE Dateien tatsächlich in
  // der aktuellen Liste vorhanden sind.
  const CROSS_LINKS = [
    ["orchestrator.py", "memory_service.py"],
    ["web_research_agent.py", "llm_service.py"],
    ["web_research_agent.py", "model_router.py"],
    ["memory/", "codebase_rag.py"],
    ["memory_service.py", "memory/"],
    ["llm_service.py", "graph_state_service.py"],
    ["control_service.py", "graph_state_service.py"],
    ["telegram_service.py", "Hand"], // besonderer Fall unten (Hub-Link)
  ];

  // Mulberry32-artiger seeded PRNG (identisch zum Mockup) — deterministisch,
  // damit das "ruhige" Sternenfeld bei jedem Start gleich aussieht statt bei
  // jedem Neuladen zu springen.
  function makeRng(seed) {
    let s = seed | 0;
    return function rnd() {
      s = (s + 0x6d2b79f5) | 0;
      let t = Math.imul(s ^ (s >>> 15), 1 | s);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function hashString(str) {
    let h = 0;
    for (let i = 0; i < str.length; i++) {
      h = (Math.imul(31, h) + str.charCodeAt(i)) | 0;
    }
    return h;
  }

  function dist(a, b) {
    return Math.hypot(a[0] - b[0], a[1] - b[1]);
  }

  // Deterministische Ausweich-Position für eine unbekannte Datei: kreist um
  // ihren Hub bei wachsendem Radius, bis ein Punkt mit genug Abstand zu
  // allen bereits belegten Punkten gefunden ist (oder die Versuche
  // aufgebraucht sind — dann wird der zuletzt geprüfte Punkt trotzdem
  // benutzt, lieber ein bisschen eng als eine fehlende Datei).
  function fallbackPosition(name, hubPos, taken) {
    const rnd = makeRng(hashString(name) ^ 0x9e3779b9);
    const MIN_DIST = 46;
    let best = null;
    for (let attempt = 0; attempt < 24; attempt++) {
      const radius = 95 + attempt * 9 + rnd() * 18;
      const angle = rnd() * Math.PI * 2;
      const p = [
        Math.round(hubPos[0] + radius * Math.cos(angle)),
        Math.round(hubPos[1] + radius * Math.sin(angle)),
      ];
      if (Math.hypot(p[0], p[1]) > MAX_RADIUS) continue;
      const okDistance = taken.every((t) => dist(p, t) >= MIN_DIST);
      if (okDistance) return p;
      best = p; // Notlösung falls kein Versuch den Mindestabstand schafft
    }
    return best || [hubPos[0], hubPos[1]];
  }

  function line(a, b, cls) {
    const dx = b[0] - a[0];
    const dy = b[1] - a[1];
    return {
      cls,
      x: a[0] + C,
      y: a[1] + C,
      w: Math.round(Math.hypot(dx, dy)),
      r: ((Math.atan2(dy, dx) * 180) / Math.PI).toFixed(2),
    };
  }

  function buildStarField(rnd, n, size, glow, warm) {
    const parts = [];
    for (let i = 0; i < n; i++) {
      const r = 740 * Math.sqrt(rnd());
      const a = rnd() * Math.PI * 2;
      const o = (0.25 + rnd() * 0.65).toFixed(2);
      const col = warm && rnd() < 0.3 ? `rgba(244,168,118,${o})` : `rgba(238,234,246,${o})`;
      parts.push(`${Math.round(r * Math.cos(a))}px ${Math.round(r * Math.sin(a))}px ${glow}px ${size}px ${col}`);
    }
    return parts.join(", ");
  }

  function el(tag, className, styleText) {
    const e = document.createElement(tag);
    if (className) e.className = className;
    if (styleText) e.style.cssText = styleText;
    return e;
  }

  // Baut das komplette Sternensystem in `systemEl` (das rotierende `.system`
  // -Element) und schreibt die Beschriftung in `captionEl`. `projectMap` ist
  // {hubs:{name:desc}, files:[{name,path,group}]} — kommt 1:1 aus dem
  // Backend, kein weiteres Fetch/Transform nötig.
  function render(systemEl, captionEl, projectMap) {
    if (!systemEl) return;
    while (systemEl.firstChild) systemEl.removeChild(systemEl.firstChild); // nie innerHTML, gleiche Disziplin wie app.js/builder-view.js

    const hubs = (projectMap && projectMap.hubs) || {};
    const files = (projectMap && projectMap.files) || [];
    const hubNames = Object.keys(HUB_POS).filter((h) => h in hubs || files.some((f) => f.group === h));
    // Immer alle drei Hubs zeigen, auch ohne Satelliten — das System soll nie leer wirken.
    const activeHubs = ["Gehirn", "Hand", "Stimme"].filter((h) => h in hubs || hubNames.includes(h));
    const shownHubs = activeHubs.length > 0 ? activeHubs : ["Gehirn", "Hand", "Stimme"];

    const lines = [];
    const dust = [];
    const nodes = [];
    const takenPositions = shownHubs.map((h) => HUB_POS[h]);
    const posByName = {};

    // Satelliten-Positionen zuerst auflösen (bekannt oder Ausweichposition),
    // damit line()/cross-links danach einfach nachschlagen können.
    const sats = files
      .filter((f) => HUB_POS[f.group])
      .map((f) => {
        const hubPos = HUB_POS[f.group];
        const pos = KNOWN_POSITIONS[f.name] || fallbackPosition(f.name, hubPos, takenPositions);
        takenPositions.push(pos);
        posByName[f.name] = { pos, group: f.group };
        return { ...f, pos, hubPos };
      });

    // Seeded PRNG fürs dekorative Sternenfeld/Staub — fester Seed wie im
    // Mockup, damit der Himmel bei jedem Start gleich ruhig aussieht.
    const rnd = makeRng(20260922);

    // Filamente + Staub je Hub (nur für tatsächlich gezeigte Hubs)
    const filamentSpec = { Gehirn: [30, 210, "dc"], Hand: [16, 110, "da"], Stimme: [16, 110, "da"] };
    shownHubs.forEach((h) => {
      const [count, maxR, cls] = filamentSpec[h] || [16, 110, "da"];
      const hubPos = HUB_POS[h];
      for (let i = 0; i < count; i++) {
        const r = 30 + rnd() * (maxR - 30);
        const a = rnd() * Math.PI * 2;
        const p = [Math.round(hubPos[0] + r * Math.cos(a)), Math.round(hubPos[1] + r * Math.sin(a))];
        if (Math.hypot(p[0], p[1]) > MAX_RADIUS) continue;
        lines.push(line(hubPos, p, cls));
        dust.push({ cls, x: p[0] + C, y: p[1] + C, s: (1.6 + rnd() * 2).toFixed(1), o: (0.55 + rnd() * 0.45).toFixed(2) });
      }
    });
    for (let m = 0; m < 70; m++) {
      const rr = 330 * Math.sqrt(rnd());
      const aa = rnd() * Math.PI * 2;
      dust.push({ cls: "mote", x: Math.round(rr * Math.cos(aa)) + C, y: Math.round(rr * Math.sin(aa)) + C, s: (1 + rnd() * 1.2).toFixed(1), o: (0.3 + rnd() * 0.6).toFixed(2) });
    }

    // Hub<->Hub Verbindungslinien
    for (let i = 0; i < shownHubs.length; i++) {
      for (let j = i + 1; j < shownHubs.length; j++) {
        lines.push(line(HUB_POS[shownHubs[i]], HUB_POS[shownHubs[j]], "hub"));
      }
    }

    // Hub->Satellit Linien
    sats.forEach((s) => {
      lines.push(line(s.hubPos, s.pos, LINE_CLASS[s.group] || "a"));
    });

    // Cross-Links aus dem Mockup, nur wenn beide Enden real vorhanden sind
    CROSS_LINKS.forEach(([from, to]) => {
      const a = posByName[from];
      if (!a) return;
      if (to === "Hand" || to === "Gehirn" || to === "Stimme") {
        if (shownHubs.includes(to)) lines.push(line(a.pos, HUB_POS[to], "a"));
        return;
      }
      const b = posByName[to];
      if (b) lines.push(line(a.pos, b.pos, "x"));
    });

    // Nodes (Hub + Satelliten) fürs Rendering
    shownHubs.forEach((h) => {
      nodes.push({ t: h, path: hubs[h] || "", cls: HUB_CLASS[h], x: HUB_POS[h][0] + C, y: HUB_POS[h][1] + C });
    });
    sats.forEach((s) => {
      nodes.push({ t: s.name, path: s.path, cls: SAT_CLASS[s.group] || "sat-a", x: s.pos[0] + C, y: s.pos[1] + C });
    });

    // ---- DOM aufbauen ----
    const ringSizes = [
      [190, 190, 300, 300],
      [106, 106, 468, 468],
      [18, 18, 644, 644],
    ];
    ringSizes.forEach(([left, top, w, h], i) => {
      const ring = el("div", "ring" + (i === 1 ? " planet" : ""), `left:${left}px;top:${top}px;width:${w}px;height:${h}px;`);
      systemEl.appendChild(ring);
    });

    lines.forEach((l) => {
      systemEl.appendChild(el("span", `ln ${l.cls}`, `left:${l.x}px;top:${l.y}px;width:${l.w}px;transform:rotate(${l.r}deg);`));
    });
    dust.forEach((d) => {
      systemEl.appendChild(el("span", `dust ${d.cls}`, `left:${d.x}px;top:${d.y}px;width:${d.s}px;height:${d.s}px;opacity:${d.o};`));
    });

    // Kleine Monde um den Gehirn-Hub — rein dekorativ, wie im Mockup
    if (shownHubs.includes("Gehirn")) {
      systemEl.appendChild(el("div", "moon-orbit core", `left:${284}px;top:${284}px;width:112px;height:112px;`)).appendChild(el("span", "moon"));
      const m1 = el("div", "moon-orbit", "left:482px;top:454px;width:68px;height:68px;");
      m1.appendChild(el("span", "moon"));
      systemEl.appendChild(m1);
      const m2 = el("div", "moon-orbit", "left:138px;top:470px;width:72px;height:72px;animation-direction:reverse;");
      m2.appendChild(el("span", "moon"));
      systemEl.appendChild(m2);
    }

    nodes.forEach((n) => {
      const star = el("span", `st ${n.cls}`, `left:${n.x}px;top:${n.y}px;`);
      if (n.path) star.title = n.path;
      systemEl.appendChild(star);
    });
    nodes.forEach((n) => {
      const pin = el("span", "pin", `left:${n.x}px;top:${n.y}px;`);
      const upright = el("span", "upright");
      const lbl = el("span", `lbl ${n.cls}`);
      lbl.textContent = n.t;
      upright.appendChild(lbl);
      pin.appendChild(upright);
      systemEl.appendChild(pin);
    });

    if (captionEl) {
      const count = sats.length;
      captionEl.textContent = `Gehirn · Hand · Stimme — ${count} Module aus trinity/ im Orbit · Hover für Pfade`;
    }

    // Sternenhintergrund (weit/nah) — auf den beiden .stars-Elementen außerhalb des Systems
    const starsFar = document.querySelector(".stars-far");
    const starsNear = document.querySelector(".stars-near");
    if (starsFar) starsFar.style.boxShadow = buildStarField(rnd, 280, 0, 0, false);
    if (starsNear) starsNear.style.boxShadow = buildStarField(rnd, 80, 0.6, 2, true);
  }

  return { render };
})();
