// Trinity Core (2026-11-09, PDF „Trinity · HUD Redesign“, Seiten 6 und 10): Linien-Struktur aus Titan und Kupfer.
//
// Der Core reagiert nur, wenn wirklich etwas passiert: jeder Zustand hängt an einem echten Backend-Signal (state
// listening/thinking/speaking, Meldungen, Vorschläge der Selbstentwicklung, neue Fakten). Endet das Signal, kehrt er
// innerhalb von 400 ms in die Ruhe zurück. Keine Glows, kein Bloom: Tiefe über Linienstärke und Deckkraft.
//
// GPU im Leerlauf (Seite 10): Geometrie einmal als Punktlisten, pro Bild nur eine Drehung; Bild nur im Takt der
// Zielframerate (15 in Ruhe, 30 aktiv, 24 bei Ereignissen, 8 ohne Fokus oder nach 5 min Ruhe, 0 verdeckt);
// Pixel Ratio begrenzt (1,5 aktiv, 1,25 Ruhe, 1 gedrosselt). Reduzierte Bewegung: ein Standbild je Zustandswechsel.
//
// Stil (Zieldatei Anhang E.1, 2026-11-14, `appearance.core_style`): „particles“ (Standard) zeigt dieselben Ringe als
// ruhiges Punkt-Netz, „lines“ die Linien-Struktur, „off“ zeichnet nichts und plant kein Bild. Knoten, Impulse,
// Bodenring und Ereignisse sind in beiden Stilen gleich.
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.TrinityCore = api;
})(typeof self !== "undefined" ? self : this, function () {
  const TAU = Math.PI * 2;
  // Namen aus Titanium Copper, Werte seit 2026-11-16 Nocturne: ivory = Text, copper = Akzent, titan = Faint
  const COLORS = { ivory: [233, 233, 237], copper: [145, 132, 217], titan: [110, 114, 135] };
  const ROTATION_S = 90;                 // ambient.rotate: eine Umdrehung in 90 s
  const SIGNAL_MS = 14000;               // ambient.signal: Kupferimpuls entlang der Struktur
  const SETTLE_MS = 400;                 // motion.core: zurück in die Ruhe
  const IDLE_LONG_MS = 5 * 60 * 1000;    // Ruhe > 5 min -> 8 fps
  const STYLES = ["particles", "lines", "off"];
  const LINK_DISTANCE = 0.3;             // Netz: Nachbarn näher als das (Einheitsmaß) werden einmal verbunden

  // Zielframerate und Pixel-Ratio-Grenze je Lage (Tabelle „Adaptive Framerate“)
  function frameBudget({ state, event, hidden, focused, idleForMs, reducedMotion }) {
    if (hidden) return { fps: 0, dpr: 0 };
    if (reducedMotion) return { fps: 0, dpr: 1.5 };
    if (state === "listening" || state === "thinking" || state === "speaking") return { fps: focused ? 30 : 15, dpr: focused ? 1.5 : 1 };
    if (event) return { fps: 24, dpr: 1.5 };
    if (!focused || idleForMs > IDLE_LONG_MS) return { fps: 8, dpr: 1 };
    return { fps: 15, dpr: 1.25 };
  }

  // --- Geometrie (einmal berechnet, Einheitsmaß; y zeigt nach oben)
  function ring(n, fn) {
    const pts = [];
    for (let i = 0; i <= n; i++) pts.push(fn((i / n) * TAU));
    return pts;
  }
  function tilt([x, y, z], ax, az) {
    const cy = Math.cos(ax), sy = Math.sin(ax);
    const y1 = y * cy - z * sy, z1 = y * sy + z * cy;
    const cz = Math.cos(az), sz = Math.sin(az);
    return [x * cz - y1 * sz, x * sz + y1 * cz, z1];
  }
  function buildGeometry() {
    // Hauptstrang: Sattel-Ring, höher als breit — beim Drehen wechselt er zwischen „S“, „8“ und „&“ (Seiten 6, 10)
    const strand = ring(220, (t) => tilt([0.78 * Math.cos(t), 1.0 * Math.cos(2 * t), 0.78 * Math.sin(t)], 0.16, -0.1));
    const echo = ring(160, (t) => tilt([0.64 * Math.cos(t), 0.78 * Math.cos(2 * t + 0.5), 0.64 * Math.sin(t)], 0.16, -0.1));
    const inner = ring(140, (t) => tilt([0.5 * Math.cos(t), 0, 0.5 * Math.sin(t)], 1.05, 0.62));
    const innerEcho = ring(120, (t) => tilt([0.4 * Math.cos(t), 0, 0.4 * Math.sin(t)], 1.05, 0.62));
    const nodes = [0.08, 0.2, 0.33, 0.46, 0.58, 0.71, 0.84, 0.95].map((f) => ({ t: f, copper: false }));
    nodes[2].copper = true; nodes[6].copper = true;          // zwei Kupferknoten mit Ring (wie Seite 6)
    // feine Verbindungen: zwischen Strang-Punkten oben und unten (Linien-Buffer)
    const threads = [];
    for (let i = 0; i < 14; i++) threads.push([Math.floor((i * 37) % 220), Math.floor((i * 37 + 95) % 220)]);
    // Sterne: fester Himmel, nur 2D
    const stars = [];
    let seed = 7;
    const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
    for (let i = 0; i < 70; i++) stars.push([rnd() * 2 - 1, rnd() * 2 - 1, 0.25 + rnd() * 0.5]);
    // Partikel-Netz: Punkte aus Strang, Echo und Innenring; Kanten zwischen Nachbarn einmal berechnet
    const particles = [];
    const take = (pts, step, size, ring) => { for (let i = 0; i < pts.length - 1; i += step) particles.push({ p: pts[i], size, ring }); };
    take(strand, 4, 1.7, "strand");
    take(echo, 5, 1.2, "echo");
    take(inner, 5, 1.4, "inner");
    const links = [];
    for (let i = 0; i < particles.length; i++) {
      for (let j = i + 1; j < particles.length; j++) {
        const a = particles[i].p, b = particles[j].p;
        if (Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]) < LINK_DISTANCE) links.push([i, j]);
      }
    }
    return { strand, echo, inner, innerEcho, nodes, threads, stars, particles, links };
  }

  // --- Projektion: Drehung um die senkrechte Achse, leichte Perspektive
  function project([x, y, z], angle, scale, cx, cy) {
    const c = Math.cos(angle), s = Math.sin(angle);
    const xr = x * c + z * s, zr = -x * s + z * c;
    const persp = 1 / (1 - zr * 0.18);
    return [cx + xr * scale * persp, cy - y * scale * persp, zr];
  }
  const rgba = (rgb, a) => `rgba(${rgb[0]},${rgb[1]},${rgb[2]},${Math.max(0, Math.min(1, a)).toFixed(3)})`;

  function create(canvas, opts = {}) {
    const ctx = canvas && canvas.getContext ? canvas.getContext("2d") : null;
    const win = opts.window || (typeof window !== "undefined" ? window : null);
    const doc = opts.document || (typeof document !== "undefined" ? document : null);
    const now = opts.now || (() => performance.now());
    const geo = buildGeometry();
    let state = "idle";
    let event = null;              // { kind: "memory"|"service", until }
    let proposal = false;          // gestrichelter neuer Knoten (Selbstentwicklung, noch nicht übernommen)
    let level = 0;                 // Mikrofonpegel 0..1, falls ein Signal kommt (sonst ruhiger Ring)
    let angle = 0;
    let lastFrame = now();
    let lastActivity = now();
    let timer = null;
    let stopped = false;
    let focused = !doc || !doc.hasFocus || doc.hasFocus();
    let mix = { active: 0, speak: 0, think: 0, listen: 0 };   // weiche Übergänge (400 ms)
    let paused = false;            // z.B. im Builder, wo der große Core nicht zu sehen ist
    let style = STYLES.includes(opts.style) ? opts.style : "particles";
    // opts.static: kleiner Core (Builder-Dock, PDF Seite 4 „statisch“) — wie reduzierte Bewegung ein Bild je Wechsel
    const reduced = () => Boolean(opts.static) || Boolean(win && win.matchMedia && win.matchMedia("(prefers-reduced-motion: reduce)").matches);
    const hidden = () => paused || Boolean(doc && doc.hidden);

    function budget() {
      if (style === "off") return { fps: 0, dpr: 1 };   // Core aus: kein Bild planen
      return frameBudget({ state, event: event && event.until > now() ? event.kind : null, hidden: hidden(), focused,
        idleForMs: now() - lastActivity, reducedMotion: reduced() });
    }

    function size(dprMax) {
      const rect = canvas.getBoundingClientRect ? canvas.getBoundingClientRect() : { width: canvas.width, height: canvas.height };
      const dpr = Math.min((win && win.devicePixelRatio) || 1, dprMax || 1);
      const w = Math.max(1, Math.round(rect.width * dpr)), h = Math.max(1, Math.round(rect.height * dpr));
      if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
      return { w, h, dpr };
    }

    function polyline(pts, color, baseAlpha, width, dpr) {
      // Segmente nach Tiefe: vorne heller und kräftiger, hinten zurückhaltend
      for (let i = 1; i < pts.length; i++) {
        const a = pts[i - 1], b = pts[i];
        const depth = (a[2] + b[2]) / 2;               // -1 hinten … +1 vorne
        ctx.strokeStyle = rgba(color, baseAlpha * (0.35 + 0.65 * (depth + 1) / 2));
        ctx.lineWidth = width * dpr * (0.7 + 0.5 * (depth + 1) / 2);
        ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.stroke();
      }
    }

    function draw(t) {
      if (!ctx) return;
      const { dpr } = budget();
      const { w, h } = size(dpr || 1);
      ctx.clearRect(0, 0, w, h);
      if (style === "off") return;
      const d = dpr || 1;
      const k = (to, cur) => cur + (to - cur) * 0.25;
      mix = { active: k(state !== "idle" ? 1 : 0, mix.active), speak: k(state === "speaking" ? 1 : 0, mix.speak),
        think: k(state === "thinking" ? 1 : 0, mix.think), listen: k(state === "listening" ? 1 : 0, mix.listen) };
      const breathe = mix.speak * 0.025 * Math.sin(t / 140);
      const scale = Math.min(w, h) * 0.3 * (1 + 0.03 * mix.listen + breathe);
      const cx = w / 2, cy = h * 0.46;
      const P = (p) => project(p, angle, scale, cx, cy);

      for (const [sx, sy, a] of geo.stars) {               // Sternenstaub
        ctx.fillStyle = rgba(COLORS.ivory, a * 0.35);
        ctx.fillRect(cx + sx * w * 0.48, cy + sy * h * 0.46, d, d);
      }
      // Bodenring: Kupfer beim Zuhören (folgt dem Pegel, falls vorhanden)
      const floorY = cy + scale * 1.32, floorR = scale * 0.95;
      ctx.lineWidth = d;
      ctx.strokeStyle = rgba(mix.listen > 0.05 ? COLORS.copper : COLORS.titan, 0.32 + 0.4 * mix.listen + 0.25 * level);
      ctx.beginPath(); ctx.ellipse(cx, floorY, floorR * (1 + 0.04 * level), floorR * 0.16, 0, 0, TAU); ctx.stroke();
      ctx.setLineDash([2 * d, 5 * d]);
      ctx.strokeStyle = rgba(COLORS.titan, 0.35);
      ctx.beginPath(); ctx.ellipse(cx, floorY, floorR * 0.66, floorR * 0.1, 0, 0, TAU); ctx.stroke();
      ctx.setLineDash([]);

      const dot = (x, y, r, color, a) => { ctx.fillStyle = rgba(color, a); ctx.beginPath(); ctx.arc(x, y, r * d, 0, TAU); ctx.fill(); };
      const halo = (x, y, r, color, a) => { ctx.strokeStyle = rgba(color, a); ctx.lineWidth = d; ctx.beginPath(); ctx.arc(x, y, r * d, 0, TAU); ctx.stroke(); };
      const strand = geo.strand.map(P), inner = geo.inner.map(P);   // Knoten und Impulse sitzen in beiden Stilen darauf
      if (style === "particles") {
        // ruhiges Netz: feine Kanten zwischen Nachbarn, jeder Punkt atmet leicht mit eigener Phase
        const pts = geo.particles.map((q, i) => P([q.p[0], q.p[1] + 0.012 * Math.sin(t / 2200 + i * 1.7), q.p[2]]));
        ctx.lineWidth = 0.7 * d;
        for (const [i, j] of geo.links) {
          const a = pts[i], b = pts[j];
          ctx.strokeStyle = rgba(COLORS.ivory, (0.07 + 0.1 * mix.think) * (0.35 + 0.65 * ((a[2] + b[2]) / 2 + 1) / 2));
          ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.stroke();
        }
        geo.particles.forEach((q, i) => {
          const p = pts[i], front = (p[2] + 1) / 2;
          const color = q.ring === "inner" && mix.speak > 0.3 ? COLORS.copper : COLORS.ivory;
          dot(p[0], p[1], q.size * (0.7 + 0.5 * front), color, (q.ring === "strand" ? 0.45 : 0.25) + 0.5 * front);
        });
      } else {
        const echo = geo.echo.map(P), innerEcho = geo.innerEcho.map(P);
        for (const [i, j] of geo.threads) {                  // feine Verbindungen
          ctx.strokeStyle = rgba(COLORS.ivory, 0.05 + 0.06 * mix.think);
          ctx.lineWidth = 0.8 * d;
          ctx.beginPath(); ctx.moveTo(strand[i][0], strand[i][1]); ctx.lineTo(strand[j][0], strand[j][1]); ctx.stroke();
        }
        polyline(innerEcho, COLORS.ivory, 0.1, 0.8, d);
        polyline(echo, COLORS.ivory, 0.14 + 0.1 * mix.think, 0.8, d);
        polyline(inner, mix.speak > 0.3 ? COLORS.copper : COLORS.ivory, 0.4 + 0.2 * mix.think, 1, d);
        polyline(strand, COLORS.ivory, 0.75, 1.4, d);
        // Achse durch das Zentrum (beim Sprechen in Kupfer)
        const top = P([0, 1.05, 0]), bottom = P([0, -1.05, 0]);
        ctx.strokeStyle = rgba(mix.speak > 0.3 ? COLORS.copper : COLORS.ivory, 0.12 + 0.3 * mix.speak);
        ctx.lineWidth = d;
        ctx.beginPath(); ctx.moveTo(top[0], top[1]); ctx.lineTo(bottom[0], bottom[1]); ctx.stroke();
      }

      const ev = event && event.until > now() ? event : null;
      const evProgress = ev ? 1 - (ev.until - now()) / ev.duration : 0;
      geo.nodes.forEach((n, i) => {
        const p = strand[Math.floor(n.t * (strand.length - 1))];
        const front = (p[2] + 1) / 2;
        const memoryHit = ev && ev.kind === "memory" && i === 2;
        const r = (n.copper ? 3.2 : 2.2) * (memoryHit ? 1.6 : 1);
        dot(p[0], p[1], r, n.copper ? COLORS.copper : COLORS.ivory, 0.45 + 0.55 * front);
        if (n.copper) halo(p[0], p[1], r * 3, COLORS.copper, 0.35 * front + (memoryHit ? 0.4 * (1 - evProgress) : 0));
      });
      // Zentrum
      dot(cx, cy, 2.4, mix.speak > 0.3 ? COLORS.copper : COLORS.ivory, 0.9);
      halo(cx, cy, 11, COLORS.ivory, 0.22);
      const innerCopper = inner[Math.floor(inner.length * 0.62)];
      dot(innerCopper[0], innerCopper[1], 2.8, COLORS.copper, 0.9);
      halo(innerCopper[0], innerCopper[1], 8, COLORS.copper, 0.35);

      // Verarbeiten: drei Impulse laufen entlang des Strangs
      if (mix.think > 0.05) {
        for (let i = 0; i < 3; i++) {
          const f = ((t / 2600) + i / 3) % 1;
          const p = strand[Math.floor(f * (strand.length - 1))];
          dot(p[0], p[1], 2.6, COLORS.copper, mix.think);
        }
      } else if (!reduced()) {
        // ambient.signal: ein leiser Kupferimpuls alle 14 s
        const f = (t % SIGNAL_MS) / SIGNAL_MS;
        if (f < 0.35) {
          const p = strand[Math.floor((f / 0.35) * (strand.length - 1))];
          dot(p[0], p[1], 1.8, COLORS.copper, 0.55 * Math.sin((f / 0.35) * Math.PI));
        }
      }
      // Dienst-Aktivität: ein Paket wandert vom Rand ins Zentrum; Memory: eine einzelne Welle
      if (ev && ev.kind === "service") {
        const from = strand[Math.floor(strand.length * 0.33)];
        dot(from[0] + (cx - from[0]) * evProgress, from[1] + (cy - from[1]) * evProgress, 2.4, COLORS.copper, 1 - evProgress * 0.4);
        halo(from[0], from[1], 7, COLORS.copper, 0.6 * (1 - evProgress));
      }
      if (ev && ev.kind === "memory") halo(cx, cy, 11 + 70 * evProgress, COLORS.copper, 0.45 * (1 - evProgress));
      // Selbstentwicklung: gestrichelter neuer Knoten wächst aus der Struktur (bis übernommen oder abgelehnt)
      if (proposal) {
        const base = strand[Math.floor(strand.length * 0.46)];
        const px = base[0] - scale * 0.22, py = base[1] + scale * 0.05;
        ctx.setLineDash([2 * d, 3 * d]);
        halo(px, py, 7, COLORS.copper, 0.8);
        ctx.strokeStyle = rgba(COLORS.copper, 0.45);
        ctx.beginPath(); ctx.moveTo(base[0], base[1]); ctx.lineTo(px, py); ctx.stroke();
        ctx.setLineDash([]);
        dot(px, py, 2.4, COLORS.copper, 0.85);
      }
    }

    function frame() {
      timer = null;
      if (stopped) return;
      const t = now();
      const { fps } = budget();
      const speed = 1 + 2 * mix.think + 0.5 * mix.listen;
      angle = (angle + ((t - lastFrame) / 1000) * (TAU / ROTATION_S) * speed) % TAU;
      lastFrame = t;
      draw(t);
      schedule(fps);
    }
    function schedule(fps) {
      if (stopped || timer) return;
      if (!fps) { lastFrame = now(); return; }       // verdeckt oder Standbild: nichts planen
      timer = setTimeout(() => (win && win.requestAnimationFrame ? win.requestAnimationFrame(frame) : frame()), 1000 / fps);
    }
    function kick() {
      if (stopped) return;
      lastActivity = now();
      if (reduced()) { draw(now()); return; }        // reduzierte Bewegung: ein Einzelbild je Zustandswechsel
      if (!hidden()) draw(now());                    // sofort sichtbar reagieren, nicht erst im nächsten Takt
      if (!timer) { lastFrame = now(); schedule(budget().fps || 0); }
    }

    if (doc) doc.addEventListener("visibilitychange", () => { if (!hidden()) kick(); });
    if (win) {
      win.addEventListener("focus", () => { focused = true; kick(); });
      win.addEventListener("blur", () => { focused = false; });
      win.addEventListener("resize", () => draw(now()));
    }
    draw(now());
    schedule(budget().fps);

    return {
      setState(next) {
        const s = ["idle", "listening", "thinking", "speaking"].includes(next) ? next : "idle";
        if (s === state) return;
        state = s;
        kick();
      },
      pulse(kind, durationMs = 1200) {
        if (kind !== "memory" && kind !== "service") return;
        event = { kind, until: now() + durationMs, duration: durationMs };
        kick();
        setTimeout(() => kick(), durationMs + SETTLE_MS);
      },
      setProposal(on) { const v = Boolean(on); if (v !== proposal) { proposal = v; kick(); } },
      setLevel(v) { level = Math.max(0, Math.min(1, Number(v) || 0)); },
      setPaused(on) {
        paused = Boolean(on);
        if (paused) { if (timer) clearTimeout(timer); timer = null; } else kick();
      },
      setStyle(next) {
        const s = STYLES.includes(next) ? next : "particles";
        if (s === style) return;
        style = s;
        kick();                                      // „off“: leert die Fläche, plant nichts; sonst wieder im Takt
      },
      style: () => style,
      stop() { stopped = true; if (timer) clearTimeout(timer); timer = null; },
      redraw() { draw(now()); },
    };
  }

  return { create, frameBudget, buildGeometry, project, STYLES };
});
