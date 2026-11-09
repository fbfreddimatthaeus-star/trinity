// TrinityOS Display — die Kugel (wichtigstes Element, siehe Vorgabe).
// Canvas 2D, ein requestAnimationFrame-Loop. Zustandswechsel werden über
// 700ms ease-in-out interpoliert (kein hartes Umschalten/"Springen"),
// darüber liegt eine kontinuierliche, phasenverschobene Sinus-Bewegung für
// organisches Pulsieren plus exponentielle Glättung der Amplitude.
//
// Aufruf wie waveform.js: window.TrinityOrb(canvas) -> { setState(state) }
window.TrinityOrb = function (canvas) {
  const ctx = canvas.getContext("2d");
  const w = canvas.width;
  const h = canvas.height;
  const cx = w / 2;
  const cy = h / 2;
  const baseRadius = Math.min(w, h) * 0.26;
  const TRANSITION_MS = 700;

  // Titanium Copper (2026-11-09): Titan in Ruhe, Kupfer bei Aktivität, Ivory beim Sprechen — kein Cyan mehr
  const STATE_PARAMS = {
    idle: { speed: 0.0006, amp: 0.05, glow: 12, inner: [120, 104, 88], outer: [40, 35, 30], alpha: 0.5 },
    listening: { speed: 0.0015, amp: 0.16, glow: 26, inner: [198, 141, 97], outer: [92, 66, 46], alpha: 0.85 },
    thinking: { speed: 0.0028, amp: 0.12, glow: 30, inner: [217, 167, 125], outer: [104, 76, 52], alpha: 0.9 },
    speaking: { speed: 0.0022, amp: 0.2, glow: 34, inner: [236, 232, 225], outer: [198, 141, 97], alpha: 0.95 },
  };

  let stateName = "idle";
  let from = { ...STATE_PARAMS.idle };
  let to = { ...STATE_PARAMS.idle };
  let current = { ...STATE_PARAMS.idle };
  let transitionStart = performance.now();
  let phase = 0;
  let level = 0.5; // exponentiell geglättete Amplitude, verhindert Sprünge
  let lastTs = performance.now();
  let running = true; // stop(): Beta 3.1 — der Ladebildschirm-Orb soll nach dem Start keine Rechenzeit mehr brauchen

  function lerp(a, b, t) {
    return a + (b - a) * t;
  }
  function lerpColor(a, b, t) {
    return [lerp(a[0], b[0], t), lerp(a[1], b[1], t), lerp(a[2], b[2], t)];
  }
  function easeInOut(t) {
    return t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;
  }

  function updateCurrent(now) {
    const elapsed = now - transitionStart;
    const t = elapsed >= TRANSITION_MS ? 1 : easeInOut(elapsed / TRANSITION_MS);
    current = {
      speed: lerp(from.speed, to.speed, t),
      amp: lerp(from.amp, to.amp, t),
      glow: lerp(from.glow, to.glow, t),
      inner: lerpColor(from.inner, to.inner, t),
      outer: lerpColor(from.outer, to.outer, t),
      alpha: lerp(from.alpha, to.alpha, t),
    };
  }

  function frame(now) {
    const dt = Math.min(now - lastTs, 100); // Cap gegen Tab-Wechsel-Sprünge
    lastTs = now;
    updateCurrent(now);

    phase += dt * current.speed;
    // Mehrere nicht-ganzzahlige Frequenzverhältnisse überlagert -> wirkt nie
    // mechanisch/synchron.
    const wobble =
      Math.sin(phase) * 0.6 + Math.sin(phase * 1.37 + 1.1) * 0.3 + Math.sin(phase * 2.19 + 2.3) * 0.1;
    const target = 0.5 + wobble * 0.5;
    level += (target - level) * 0.09;

    const radius = baseRadius * (1 + current.amp * (level - 0.5) * 2);
    const [ir, ig, ib] = current.inner;
    const [or_, og, ob] = current.outer;

    ctx.clearRect(0, 0, w, h);
    ctx.save();
    ctx.shadowColor = `rgba(${ir}, ${ig}, ${ib}, 0.85)`;
    ctx.shadowBlur = current.glow;

    const gradient = ctx.createRadialGradient(cx, cy, radius * 0.08, cx, cy, radius);
    gradient.addColorStop(0, `rgba(${ir}, ${ig}, ${ib}, ${current.alpha})`);
    gradient.addColorStop(1, `rgba(${or_}, ${og}, ${ob}, 0)`);

    ctx.beginPath();
    ctx.arc(cx, cy, radius, 0, Math.PI * 2);
    ctx.fillStyle = gradient;
    ctx.fill();
    ctx.restore();

    if (running) requestAnimationFrame(frame);
  }

  requestAnimationFrame(frame);

  return {
    setState(next) {
      if (!STATE_PARAMS[next] || next === stateName) return;
      stateName = next;
      from = { ...current };
      to = { ...STATE_PARAMS[next] };
      transitionStart = performance.now();
    },
    stop() {
      running = false;
    },
  };
};
