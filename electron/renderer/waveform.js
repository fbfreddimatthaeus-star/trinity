// Gemeinsame Waveform-Animation für Haupt-HUD (index.html) + TrinityOS Shell
// (shell.html) — 4 States (idle/listening/thinking/speaking), siehe CLAUDE.md.
window.TrinityWaveform = function attachWaveform(canvas, stateLabelEl) {
  const ctx = canvas.getContext("2d");
  const BAR_COUNT = 22;
  const seeds = Array.from({ length: BAR_COUNT }, () => Math.random() * Math.PI * 2);
  let currentState = "idle";

  const STATE_STYLE = {
    idle: { color: "#9184D9", amp: 0.15, speed: 0.02 },
    listening: { color: "#9184D9", amp: 0.9, speed: 0.08 },
    thinking: { color: "#9184D9", amp: 0.5, speed: 0.15, pulse: true },
    speaking: { color: "#f5fdff", amp: 0.75, speed: 0.12 },
  };

  function setState(state) {
    currentState = STATE_STYLE[state] ? state : "idle";
    if (stateLabelEl) stateLabelEl.textContent = currentState.toUpperCase();
  }

  function draw(t) {
    const style = STATE_STYLE[currentState] || STATE_STYLE.idle;
    ctx.clearRect(0, 0, canvas.width, canvas.height);

    const barWidth = canvas.width / BAR_COUNT;
    const midY = canvas.height / 2;
    const pulseFactor = style.pulse ? 0.6 + 0.4 * Math.sin(t * 0.004) : 1;

    ctx.fillStyle = style.color;
    ctx.globalAlpha = 0.9;

    for (let i = 0; i < BAR_COUNT; i++) {
      const wobble = Math.sin(t * style.speed * 0.01 + seeds[i]);
      const h = Math.max(3, Math.abs(wobble) * style.amp * pulseFactor * (canvas.height * 0.5));
      const x = i * barWidth + barWidth * 0.2;
      const w = barWidth * 0.6;
      ctx.fillRect(x, midY - h / 2, w, h);
    }
    ctx.globalAlpha = 1;
    requestAnimationFrame(draw);
  }
  requestAnimationFrame(draw);

  return { setState };
};
