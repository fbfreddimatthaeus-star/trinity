// TRINITY Ambient Display — Kugel + Hintergrundlicht (Canvas 2D)
// Siehe TRINITY_DISPLAY_SPEC.md §3+§4 fuer die verbindlichen Werte
// (Farben, Blend-Modes, Frequenzen). Ein einziger requestAnimationFrame-
// Loop treibt beide Canvases (Kugel + Hintergrundlicht) synchron an.
//
// Die Kugel-Groesse/-Position wird bewusst NICHT hier animiert — das
// Canvas-Element wird nie neu erzeugt, nur seine CSS-Groesse per Klasse
// umgeschaltet (siehe display-styles.css), damit die interne Animation
// beim Uebergang gross<->klein nicht springt.

const STATE_PARAMS = {
  idle: { speed: 0.16, amplitude: 0.10, glow: 0.55, drift: 0.5 },
  listening: { speed: 0.62, amplitude: 0.34, glow: 1.00, drift: 1.5 },
  thinking: { speed: 1.15, amplitude: 0.20, glow: 0.80, drift: 3.0 },
  speaking: { speed: 0.48, amplitude: 0.46, glow: 0.95, drift: 1.0 },
};

// Zehn nicht ganzzahlig verwandte Frequenzen, zwei pro Hintergrund-Lichtfeld
// (je eine fuer x- und y-Bewegung) — siehe Spec §4: "kein gemeinsamer Takt".
const BG_FREQUENCIES = [0.011, 0.017, 0.019, 0.023, 0.029, 0.031, 0.037, 0.041, 0.047, 0.053];

const BG_FIELDS = [
  { color: '124,112,214', r: 260 }, // lila
  { color: '80,220,160', r: 220 },  // gruen
  { color: '145,132,217', r: 300 },
  { color: '90,200,150', r: 200 },
  { color: '155,145,225', r: 240 },
];

function createOrbRenderer(orbCanvas, bgCanvas) {
  const orbCtx = orbCanvas.getContext('2d');
  const bgCtx = bgCanvas.getContext('2d');

  const ORB_SIZE = 760;
  const BG_W = 1920;
  const BG_H = 1080;
  orbCanvas.width = ORB_SIZE;
  orbCanvas.height = ORB_SIZE;
  bgCanvas.width = BG_W;
  bgCanvas.height = BG_H;

  let stateName = 'idle';
  let level = 0.1;
  let phase = 0;
  let raf = null;

  // Positionen/Farben der Marmor-Schlieren einmal vorab festlegen (Frequenz
  // pro Schliere unterschiedlich, siehe Spec: "aus Sinus/Kosinus mit
  // unterschiedlichen Frequenzen pro Schliere").
  const STREAKS = [
    { color: '122,104,216', freq: 0.7, r: 210, screen: true, alpha: 0.92 },
    { color: '181,171,252', freq: 1.1, r: 160, screen: true, alpha: 0.92 },
    { color: '210,206,253', freq: 1.6, r: 120, screen: true, alpha: 0.92 },
    { color: '16,201,122', freq: 0.5, r: 190, screen: false, alpha: 0.70 },
    { color: '47,226,143', freq: 0.9, r: 140, screen: false, alpha: 0.70 },
    { color: '107,245,174', freq: 1.4, r: 110, screen: false, alpha: 0.70 },
    { color: '143,127,240', freq: 0.65, r: 170, screen: false, alpha: 0.70 },
    { color: '201,194,255', freq: 1.25, r: 100, screen: false, alpha: 0.70 },
  ];

  function setState(name) {
    if (STATE_PARAMS[name]) stateName = name;
  }

  function drawOrb() {
    const p = STATE_PARAMS[stateName] || STATE_PARAMS.idle;
    const target = p.amplitude * (0.5 + 0.5 * Math.sin(phase * 1.3))
      + p.amplitude * 0.3 * Math.sin(phase * 2.7 + 1);
    level += (target - level) * 0.09;

    const cx = ORB_SIZE / 2;
    const cy = ORB_SIZE / 2;
    const radius = ORB_SIZE * 0.36;
    const glow = p.glow;

    orbCtx.clearRect(0, 0, ORB_SIZE, ORB_SIZE);

    // 1. Hof — Radialgradient ausserhalb der Kugel
    const auraAlpha = 0.10 + glow * level * 0.5;
    const aura = orbCtx.createRadialGradient(cx, cy, radius * 0.85, cx, cy, radius * 1.9);
    aura.addColorStop(0, `rgba(145,132,217,${(auraAlpha).toFixed(3)})`);
    aura.addColorStop(1, `rgba(80,220,160,0)`);
    orbCtx.save();
    orbCtx.globalCompositeOperation = 'lighter';
    orbCtx.fillStyle = aura;
    orbCtx.fillRect(0, 0, ORB_SIZE, ORB_SIZE);
    orbCtx.restore();

    // Ab hier in die Kugel geclippt
    orbCtx.save();
    orbCtx.beginPath();
    orbCtx.arc(cx, cy, radius, 0, Math.PI * 2);
    orbCtx.clip();

    // 2a. Basis
    orbCtx.fillStyle = '#141822';
    orbCtx.fillRect(cx - radius, cy - radius, radius * 2, radius * 2);

    // 2b. Marmor-Schlieren
    const drift = p.drift;
    STREAKS.forEach((s, i) => {
      const t = phase * (0.15 + s.freq * 0.12) + i * 1.7;
      const dx = Math.cos(t * drift * 0.3 + i) * radius * 0.5;
      const dy = Math.sin(t * drift * 0.25 + i * 1.3) * radius * 0.5;
      const x = cx + dx;
      const y = cy + dy;
      const grad = orbCtx.createRadialGradient(x, y, 0, x, y, s.r * (0.7 + level * 0.6));
      grad.addColorStop(0, `rgba(${s.color},${s.alpha})`);
      grad.addColorStop(1, `rgba(${s.color},0)`);
      orbCtx.save();
      orbCtx.globalCompositeOperation = s.screen ? 'screen' : 'source-over';
      orbCtx.filter = `blur(${(s.r * 0.16).toFixed(1)}px) saturate(1.75) brightness(1.28)`;
      orbCtx.fillStyle = grad;
      orbCtx.beginPath();
      orbCtx.arc(x, y, s.r, 0, Math.PI * 2);
      orbCtx.fill();
      orbCtx.restore();
    });

    // 3. Adern — multiply-Flecken fuer Kontrast
    orbCtx.save();
    orbCtx.globalCompositeOperation = 'multiply';
    orbCtx.filter = 'none';
    [0, 1, 2].forEach((i) => {
      const t = phase * 0.2 + i * 2.1;
      const x = cx + Math.sin(t) * radius * 0.4;
      const y = cy + Math.cos(t * 0.8) * radius * 0.4;
      const grad = orbCtx.createRadialGradient(x, y, 0, x, y, radius * 0.5);
      grad.addColorStop(0, 'rgba(27,29,36,0.20)');
      grad.addColorStop(1, 'rgba(27,29,36,0)');
      orbCtx.fillStyle = grad;
      orbCtx.beginPath();
      orbCtx.arc(x, y, radius * 0.5, 0, Math.PI * 2);
      orbCtx.fill();
    });
    orbCtx.restore();

    // 4. Kugel-Shading — Licht oben links, Rand nach aussen abgedunkelt
    orbCtx.filter = 'none';
    orbCtx.globalCompositeOperation = 'source-over';
    const shade = orbCtx.createRadialGradient(
      cx - radius * 0.35, cy - radius * 0.4, radius * 0.1,
      cx, cy, radius * 1.05,
    );
    shade.addColorStop(0, 'rgba(255,255,255,0.22)');
    shade.addColorStop(0.55, 'rgba(255,255,255,0)');
    shade.addColorStop(1, 'rgba(12,13,21,0.78)');
    orbCtx.fillStyle = shade;
    orbCtx.fillRect(cx - radius, cy - radius, radius * 2, radius * 2);

    orbCtx.restore(); // Clip aufheben

    // 5. Randlicht
    orbCtx.save();
    orbCtx.strokeStyle = `rgba(210,206,253,${(0.20 + level * 0.5).toFixed(3)})`;
    orbCtx.lineWidth = 2;
    orbCtx.beginPath();
    orbCtx.arc(cx, cy, radius, 0, Math.PI * 2);
    orbCtx.stroke();

    orbCtx.strokeStyle = `rgba(110,240,176,${(0.14 + level * 0.35).toFixed(3)})`;
    orbCtx.lineWidth = 3;
    orbCtx.beginPath();
    orbCtx.arc(cx, cy, radius, Math.PI * 1.15, Math.PI * 1.85);
    orbCtx.stroke();
    orbCtx.restore();

    return { level, glow };
  }

  function drawBackground(glow, level) {
    bgCtx.clearRect(0, 0, BG_W, BG_H);
    bgCtx.save();
    bgCtx.globalCompositeOperation = 'lighter';
    bgCtx.filter = 'blur(90px)';

    const brightness = 0.75 + 0.35 * glow;

    BG_FIELDS.forEach((f, i) => {
      const fx1 = BG_FREQUENCIES[(i * 2) % BG_FREQUENCIES.length];
      const fx2 = BG_FREQUENCIES[(i * 2 + 1) % BG_FREQUENCIES.length];
      const x = BG_W * (0.2 + 0.6 * (0.5 + 0.5 * Math.sin(phase * fx1 * 10 + i * 3.1)));
      const y = BG_H * (0.2 + 0.6 * (0.5 + 0.5 * Math.cos(phase * fx2 * 10 + i * 1.7)));
      const alphaMod = 0.10 + 0.10 * (0.5 + 0.5 * Math.sin(phase * fx1 * 4 + i));
      const radiusMod = f.r * (0.9 + 0.2 * Math.sin(phase * fx2 * 3 + i * 2));

      const grad = bgCtx.createRadialGradient(x, y, 0, x, y, radiusMod);
      grad.addColorStop(0, `rgba(${f.color},${(alphaMod * brightness).toFixed(3)})`);
      grad.addColorStop(1, `rgba(${f.color},0)`);
      bgCtx.fillStyle = grad;
      bgCtx.beginPath();
      bgCtx.arc(x, y, radiusMod, 0, Math.PI * 2);
      bgCtx.fill();
    });

    bgCtx.restore();
  }

  function frame() {
    const { level: lv, glow } = drawOrb();
    drawBackground(glow, lv);
    phase += 0.016 * (STATE_PARAMS[stateName] || STATE_PARAMS.idle).speed * 4;
    raf = requestAnimationFrame(frame);
  }

  function start() {
    if (raf === null) frame();
  }

  function stop() {
    if (raf !== null) cancelAnimationFrame(raf);
    raf = null;
  }

  return { setState, start, stop };
}

if (typeof module !== 'undefined') {
  module.exports = { createOrbRenderer };
}
