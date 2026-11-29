"use strict";

// HUD „Titanium Copper“ (2026-11-09, Nutzer-Auftrag: PDF „Trinity · HUD Redesign“): Design-Tokens, Layout-Maße,
// Chat-Zustände und die reinen Hilfsfunktionen der rechten Sidebar (nur echte Daten).

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const ROOT = path.join(__dirname, "..");
const html = fs.readFileSync(path.join(ROOT, "renderer", "index.html"), "utf-8");
const setupHtml = fs.readFileSync(path.join(ROOT, "renderer", "setup.html"), "utf-8");
const appSrc = fs.readFileSync(path.join(ROOT, "renderer", "app.js"), "utf-8");
const Hud = require(path.join(ROOT, "renderer", "hud-layout.js"));
const withoutComments = (src) => src.replace(/<!--[\s\S]*?-->/g, "").replace(/\/\*[\s\S]*?\*\//g, "");

describe("Design-Tokens: Aufbau aus dem PDF (Seite 5), Werte Nocturne (2026-11-16)", () => {
  const tokens = {
    "--bg": "#161826", "--surface": "#1C1E2B", "--surface-2": "#232532", "--elevated": "#2B2D3B", "--border": "#3F424D",
    "--text": "#E9E9ED", "--text-muted": "#A3A7BA", "--text-meta": "#8A8EA3", "--text-faint": "#6E7287",
    "--accent": "#9184D9", "--accent-hi": "#A79DE1",
  };
  for (const [name, value] of Object.entries(tokens)) {
    it(`${name} = ${value}`, () => assert.match(html, new RegExp(`${name}:${value};`)));
  }

  it("Inter und Geist Mono, Radien 4/8/14, Topbar 44 px, Sidebars 184/304 px, kompakt 56 px", () => {
    assert.match(html, /--font-sans:'Inter'/);
    assert.match(html, /--r-chip:4px; --r-card:8px; --r-float:14px;/);
    assert.match(html, /--font-mono:'Geist Mono'/);
    assert.match(html, /--topbar:44px; --side-l:184px; --side-r:304px;/);
    assert.match(html, /#panel\.side-l-compact\{--side-l:56px;\}/);
  });

  it("Motion-Tokens und Kurven (Seite 4)", () => {
    assert.match(html, /--ease:cubic-bezier\(\.2,0,0,1\); --ease-enter:cubic-bezier\(\.05,\.7,\.1,1\); --ease-exit:cubic-bezier\(\.3,0,\.8,\.15\)/);
    assert.match(html, /--t-hover:180ms; --t-ui:220ms; --t-expand:280ms; --t-stage:360ms; --t-core:400ms;/);
  });

  it("kein Cyan, kein Iron-Man-Blau, keine alten Schriften mehr — HUD und Setup", () => {
    for (const src of [html, setupHtml]) {
      const code = withoutComments(src);
      assert.ok(!/#00d4ff|0,\s*212,\s*255|#050a0e/i.test(code), "Cyan/Blau gefunden");
      assert.ok(!/Orbitron|Rajdhani|IBM Plex|Space Grotesk/.test(code), "alte Schrift gefunden");
    }
  });

  it("das Setup lädt die lokalen Schriften (font-src 'self') und nutzt dieselben Tokens", () => {
    assert.match(setupHtml, /font-src 'self'/);
    assert.match(setupHtml, /<link rel="stylesheet" href="fonts\/fonts\.css" \/>/);
    assert.match(setupHtml, /--accent:#9184D9;/);
  });
});

describe("Layout (Seiten 1–3, 11)", () => {
  it("Topbar: Stage/Build, Sprachzustand, Modus, Systemstatus, Uhr", () => {
    for (const id of ["mode-core-btn", "builder-link", "voice-pill", "state-label", "mode-label", "stat-model", "stat-vault", "conn", "tb-clock", "calibrate-btn"]) {
      assert.match(html, new RegExp(`id="${id}"`), id);
    }
    assert.match(html, /id="mode-core-btn" type="button">Stage</);
  });

  it("linke Sidebar mit den acht Bereichen aus Zieldatei v6.0 21.2 (scrollend), Kompakt-Schalter und Fußzeile", () => {
    const groups = [...html.matchAll(/<div class="rail-group meta">([^<]+)<\/div>/g)].map((m) => m[1]);
    assert.deepEqual(groups, ["Übersicht", "Agenten", "Aufgaben", "Workflows", "Modelle &amp; Verbrauch", "Verlauf", "Marktplatz", "Einstellungen"]);
    assert.match(html, /<div class="rail-scroll">/);
    assert.match(html, /\.rail-scroll\{flex:1;min-height:0;overflow-y:auto;[^}]*scrollbar-color:var\(--border\) transparent;/);
    assert.match(html, /id="rail-compact-btn"/);
    assert.match(html, /id="user-name"/);
  });

  it("rechte Sidebar: Relevant now, Unterhaltung, Activity, Memory, Models, Self-Development, Notifications", () => {
    for (const sec of ["inbox", "relevant", "conversation", "activity", "memory", "models", "selfdev"]) {
      assert.match(html, new RegExp(`class="rr-sec" data-sec="${sec}"`), sec);
    }
    assert.match(html, /id="rn-list"/);
    assert.match(html, /id="rr-notices"/);
  });

  it("Memory-Karte bleibt sichtbar und zeigt einen Leer-Zustand (Anhang E.1)", () => {
    assert.match(html, /data-sec="memory">\s*<button[^>]*>.*<\/button>\s*<div class="rr-body" id="rr-memory"><div class="rr-empty">Noch nichts Neues gemerkt\.<\/div>/);
    const src = fs.readFileSync(path.join(__dirname, "..", "renderer", "hud-layout.js"), "utf-8");
    assert.match(src, /sec\.hidden = cards\.length === 0 && name !== "memory"/);
    assert.match(src, /name === "memory"\) box\.appendChild\(el\("div", "rr-empty", "Noch nichts Neues gemerkt\."\)\)/);
  });

  it("Chat: Verlauf höchstens 72 % der Stage, Lesespalte bis 720 px, Eingabe 600 px, Esc klappt ein", () => {
    assert.match(html, /#panel\.chat-open #transcript\{max-height:72%/);
    assert.match(html, /#transcript\{[^}]*width:min\(720px,100%\)/);
    assert.match(html, /\.chat-bar\{width:600px/);
    assert.match(html, /<textarea id="text-input" rows="1"/);
    assert.match(html, /id="chat-collapse"[^>]*>Verlauf einklappen <kbd>Esc<\/kbd>/);
  });

  it("gefülltes Kupfer genau für die Primäraktion (Senden)", () => {
    assert.match(html, /#send-btn\{[^}]*background:var\(--accent\)/);
  });

  it("hud-layout.js lädt vor app.js, app.js reicht die Ereignisse durch", () => {
    assert.ok(html.indexOf('src="hud-layout.js"') < html.indexOf('src="app.js"'));
    for (const hook of ["hud?.onState(state)", "hud?.onMessage(data)", "hud?.onNotice(data)", "hud?.onGraphState(data)", "hud?.onActivity(data.entry)", "hud?.seedActivity(data.items)", "hud?.setNoticeCount(count)"]) {
      assert.ok(appSrc.includes(hook), hook);
    }
  });

  it("Enter sendet, Shift+Enter macht eine neue Zeile", () => {
    assert.match(appSrc, /if \(e\.key === "Enter" && !e\.shiftKey && !e\.isComposing\)/);
  });
});

describe("hud-layout.js — reine Hilfsfunktionen", () => {
  it("Sprachzustand auf Deutsch", () => {
    assert.equal(Hud.stateText("listening"), "Hört zu");
    assert.equal(Hud.stateText("speaking"), "Spricht");
    assert.equal(Hud.stateText("irgendwas"), "Bereit");
  });

  it("Uhrzeit HH:MM", () => {
    assert.equal(Hud.formatClock(new Date(2026, 10, 9, 7, 5)), "07:05");
  });

  it("Karten landen in ihrem Abschnitt, Unbekanntes unter Relevant now", () => {
    const parts = Hud.splitCards([{ tag: "Vault" }, { tag: "Memory" }, { tag: "Models" }, { tag: "Self-Dev" }, { tag: "Neu" }, null]);
    assert.equal(parts.relevant.length, 2);
    assert.equal(parts.memory.length, 1);
    assert.equal(parts.models.length, 1);
    assert.equal(parts.selfdev.length, 1);
    assert.deepEqual(Hud.splitCards(undefined), { relevant: [], memory: [], models: [], selfdev: [] });
  });

  it("Modelle aus graph_state: lokale immer, Cloud nur wenn aktiv", () => {
    const lines = Hud.modelLines([
      { type: "model", label: "qwen2.5:7b", meta: "lokal · standard", state: "active" },
      { type: "model", label: "llama3.1:8b", meta: "lokal · fallback", state: "idle" },
      { type: "model", label: "Claude", meta: "cloud", state: "idle" },
      { type: "service", label: "STT", meta: "lokal", state: "active" },
    ]);
    assert.deepEqual(lines, [
      { name: "qwen2.5:7b", state: "aktiv", primary: true },
      { name: "llama3.1:8b", state: "idle", primary: false },
    ]);
  });

  it("Anteil lokaler Antworten", () => {
    assert.equal(Hud.localShare([]), null);
    assert.equal(Hud.localShare(["qwen2.5:7b · lokal", "openai/gpt-oss-120b · Groq", "llama3.1:8b · lokal", "qwen2.5:7b · lokal"]), 75);
  });

  it("Betriebsmodell als Text", () => {
    assert.equal(Hud.modeText("mixed"), "Gemischt");
    assert.equal(Hud.modeText(undefined), "Nicht gewählt");   // nie gewählt heißt nicht „Lokal“ (14.11.)
  });

  it("Auslastung (Vorschlag b): Prozent und Speicher, Unbekanntes als „–“", () => {
    assert.deepEqual(Hud.loadStats({ cpu: 12.4, ram: 77, ram_used_gb: 12.3, ram_total_gb: 15.9, gpu: 6, vram_used_gb: 2.4 }), [
      ["CPU", "12 %", null, 12.4],
      ["RAM", "77 %", "RAM 12,3 GB von 15,9 GB", 77],
      ["GPU", "6 %", "Grafikspeicher 2,4 GB", 6],
    ]);
    assert.deepEqual(Hud.loadStats({ cpu: null, ram: "viel" }).map((i) => i[1]), ["–", "–", "–"]);
    assert.deepEqual(Hud.loadStats(undefined).map((i) => i[2]), [null, null, null]);
  });

  it("Auslastung: eigener Abschnitt, versteckt bis zum ersten system_load, app.js reicht es durch", () => {
    assert.match(html, /<section class="rr-sec" data-sec="system" hidden>\s*<button class="rr-h" type="button"><span class="meta">Auslastung<\/span><span class="rr-count" id="rr-count-system"><\/span><\/button>\s*<div class="rr-body" id="rr-system"><\/div>/);
    assert.match(appSrc, /data\.type === "system_load"\) \{\s*hud\?\.onSystemLoad\(data\);/);
  });
});

describe("Stufe 4 — Breakpoints, Builder-Dock, reduzierte Bewegung (PDF Seiten 4 und 12)", () => {
  it("Breakpoints nach Fensterbreite in DIP", () => {
    assert.deepEqual(Hud.breakpoint(1920), { leftCompact: false, rightCompact: false });
    assert.deepEqual(Hud.breakpoint(1440), { leftCompact: true, rightCompact: false });
    assert.deepEqual(Hud.breakpoint(1100), { leftCompact: true, rightCompact: true });
    assert.deepEqual(Hud.breakpoint(900), { leftCompact: true, rightCompact: true });
  });

  it("rechts kompakt 48 px, Overlay mit 304 px, Umschalter in der Kopfzeile", () => {
    assert.match(html, /#panel\.side-r-compact\{--side-r:48px;\}/);
    assert.match(html, /#panel\.side-r-compact\.rr-open \.rail-right\{position:absolute;right:0;top:0;bottom:0;width:304px;/);
    assert.match(html, /id="rr-toggle"/);
  });

  it("im Builder dockt ein statischer Core unten links (130 px), der große pausiert", () => {
    assert.match(html, /<canvas id="builder-core" aria-hidden="true"><\/canvas>/);
    assert.match(html, /#builder-core\{position:absolute;left:28px;bottom:22px;width:130px;height:130px;/);
    assert.match(appSrc, /TrinityCore\?\.create\(document\.getElementById\("builder-core"\), \{ static: true \}\)/);
    assert.match(appSrc, /core\?\.setPaused\(true\)/);
    assert.match(appSrc, /core\?\.setPaused\(false\)/);
  });

  it("Kopfzeile passt bis 960 px: Doppeltes weicht, das Entwicklermodus-Signal bleibt (Live-Prüfung 2026-11-16)", () => {
    assert.match(html, /@media \(max-width:1499px\)\{ #mode-label,#stat-model,#stat-vault\{display:none;\} \}/);
    const narrow = html.match(/@media \(max-width:1105px\)\{([^}]*\}[^}]*\})/);
    assert.ok(narrow, "Stufe unter 1106 px fehlt");
    assert.match(narrow[1], /\.tb-stat:not\(\.tb-devmode\) b\{display:none;\}/);
    const hidden = [...html.matchAll(/([^{}]+)\{display:none;\}/g)].map((m) => m[1]);
    assert.ok(!hidden.some((sel) => /#stat-devmode(?!:not)|\.tb-devmode(?!\))/.test(sel)), "Entwicklermodus bleibt sichtbar (Zieldatei 6.4)");
    assert.match(html, /@media \(max-width:1365px\)\{ \.top-bar:has\(#stat-devmode:not\(\[hidden\]\)\) #calibrate-btn\{display:none;\} \}/);
  });

  it("mit navigation_v2 weichen Modell und Vault schon unter 1800 px (Abnahme 2026-11-25: Strg+K bei 1536 px außerhalb)", () => {
    assert.match(html, /@media \(max-width:1799px\)\{ #panel\.nav-v2 :is\(#mode-label,#stat-model,#stat-vault\)\{display:none;\} \}/);
    assert.match(html, /@media \(max-width:1849px\)\{ #panel\.nav-v2 \.top-bar:has\(#stat-devmode:not\(\[hidden\]\)\) #calibrate-btn\{display:none;\} \}/);
  });

  it("rechte Leiste: Abschnittsköpfe, Umschalter und Meldungen zeigen den Tastaturfokus", () => {
    assert.match(html, /\.rr-h:focus-visible,\.rr-toggle:focus-visible,\.rr-notices:focus-visible\{outline:2px solid var\(--accent\);/);
    assert.match(html, /\.chat-chip:focus-visible\{outline:2px solid var\(--accent\);/);
    assert.match(html, /\.chat-bar:has\(#text-input:focus\)\{border-color:var\(--accent\);/);
  });

  it("die ausgeblendete Ansicht (Stage oder Build) liegt nicht in der Tab-Reihenfolge", () => {
    assert.match(html, /#builder-view\{[^}]*opacity:0;[^}]*visibility:hidden;[^}]*visibility 0s linear var\(--t-stage\)/);
    assert.match(html, /#panel\.builder-active #builder-view\{[^}]*visibility:visible;/);
    assert.match(html, /#panel\.builder-active #chat-view\{[^}]*visibility:hidden;/);
  });

  it("reduzierte Bewegung: Überblendung 120 ms, keine Dauer-Animation", () => {
    assert.match(html, /@media \(prefers-reduced-motion: reduce\)\{\s*#panel \*, #panel \*::before, #panel \*::after\{transition-duration:120ms !important;/);
  });
});

describe("Stufe 5 — Shell und Dashboard im selben Design", () => {
  const read = (rel) => fs.readFileSync(path.join(ROOT, ...rel.split("/")), "utf-8");
  const windows = {
    shell: read("renderer/shell.html"),
    dashboard: fs.readFileSync(path.join(ROOT, "..", "backend", "dashboard", "static", "index.html"), "utf-8"),
  };
  for (const [name, src] of Object.entries(windows)) {
    it(`${name}: Nocturne-Tokens (Dashboard: neutral plus /theme.css), Inter, kein Cyan und kein Kupfer fest, keine alten Schriften`, () => {
      // Marketplace 5a: das Dashboard holt die Theme-Farben vom Server (theme_css), fest steht nur das neutrale Fallback
      if (name === "dashboard") assert.match(src, /--accent:\s?#A0A0A0;[\s\S]*<link href="\/theme\.css" rel="stylesheet" \/>/i);
      else assert.match(src, /--accent:\s?#9184D9;/i);
      assert.match(src, /Inter/);
      const code = withoutComments(src);
      assert.ok(!/#00d4ff|0,\s*212,\s*255|#050a0e|#C68D61|#10100F/i.test(code), "alte Farbe gefunden");
      assert.ok(!/Orbitron|Rajdhani|IBM Plex|Space Grotesk/.test(code), "alte Schrift gefunden");
    });
  }

  it("die Shell zeigt den Linien-Core und lädt die Schriften lokal", () => {
    for (const src of [windows.shell]) {
      assert.match(src, /<script src="core\.js"><\/script>/);
      assert.match(src, /font-src 'self'/);
      assert.match(src, /<link rel="stylesheet" href="fonts\/fonts\.css" \/>/);
    }
    assert.match(read("renderer/shell.js"), /core\?\.setState\(data\.state\)/);
    assert.ok(!fs.existsSync(path.join(ROOT, "renderer", "orb.js")), "orb.js ist ersetzt");
  });

  it("Diagramme im Workspace: Akzent zuerst, keine Cyan-Achsen", () => {
    const pv = read("renderer/projection-view.js");
    assert.match(pv, /range: \{ category: \["#9184D9"/);
    assert.ok(!/#00d4ff|#a0c8e0|0xa0c8e0/i.test(pv));
  });
});

describe("Anhang E.1 — Audio-Mute: zwei getrennte Tasten (Nutzer-Entscheidung 2026-11-13)", () => {
  function fakeButton() {
    const attrs = {};
    const handlers = {};
    return {
      attrs, title: "",
      setAttribute(name, value) { attrs[name] = value; },
      addEventListener(type, fn) { handlers[type] = fn; },
      click() { handlers.click?.(); },
    };
  }
  function hudWithButtons(onMute) {
    const buttons = { "mic-btn": fakeButton(), "voice-btn": fakeButton() };
    const doc = {
      getElementById: (id) => buttons[id] || null,
      querySelector: () => null, querySelectorAll: () => [], addEventListener() {}, createElement: () => ({}),
    };
    const hud = Hud.create(doc, { noTimers: true, onMute });
    return { hud, mic: buttons["mic-btn"], voice: buttons["voice-btn"] };
  }

  it("Markup: Mikrofon- und Stimme-Taste mit aria-pressed, Kanal im Namen; mic-btn bleibt für die Tour", () => {
    assert.match(html, /<button id="mic-btn" type="button" aria-pressed="false" aria-label="Mikrofon stumm schalten"/);
    assert.match(html, /<button id="voice-btn" type="button" aria-pressed="false" aria-label="Stimme stumm schalten"/);
    assert.match(html, /\[aria-pressed="true"\] \.mute-slash\{display:inline;\}/);
  });

  it("ein Klick fragt das Backend, gezeigt wird erst der bestätigte Zustand", () => {
    const calls = [];
    const { hud, mic, voice } = hudWithButtons((channel, muted) => calls.push([channel, muted]));
    mic.click();
    assert.deepEqual(calls, [["mic", true]]);
    assert.equal(mic.attrs["aria-pressed"], "false", "ohne Bestätigung bleibt die Taste, wie sie war");
    hud.setMute({ type: "mute_state", mic: true, voice: false });
    assert.equal(mic.attrs["aria-pressed"], "true");
    assert.equal(mic.attrs["aria-label"], "Mikrofon einschalten");
    assert.match(mic.title, /^Mikrofon stumm: .*Win\+J/);
    assert.equal(voice.attrs["aria-pressed"], "false");
    assert.match(voice.title, /^Stimme an:/);
    mic.click();
    voice.click();
    assert.deepEqual(calls, [["mic", true], ["mic", false], ["voice", true]]);
    hud.setMute({ voice: true });   // fehlender Kanal bleibt unverändert
    assert.equal(mic.attrs["aria-pressed"], "true");
    assert.equal(voice.attrs["aria-label"], "Stimme einschalten");
  });

  it("app.js schickt set_mute statt wake und reicht mute_state an den HUD", () => {
    assert.match(appSrc, /onMute: \(channel, muted\) => send\(\{ type: "set_mute", channel, muted \}\)/);
    assert.match(appSrc, /data\.type === "mute_state"\) \{\s*hud\?\.setMute\(data\);/);
    assert.ok(!/onMic/.test(appSrc), "die Mikrofon-Taste startet keine Aufnahme mehr (Win+J bleibt)");
  });
});

describe("Zieldatei 30.6 — globaler Kill Switch: Knopf „Alles stoppen“", () => {
  function hudWithHalt(onHalt) {
    const attrs = {};
    const handlers = {};
    const btn = { attrs, title: "", setAttribute(n, v) { attrs[n] = v; }, addEventListener(t, fn) { handlers[t] = fn; },
      click() { handlers.click?.(); } };
    const doc = {
      getElementById: (id) => (id === "halt-btn" ? btn : null),
      querySelector: () => null, querySelectorAll: () => [], addEventListener() {}, createElement: () => ({}),
    };
    return { hud: Hud.create(doc, { noTimers: true, onHalt }), btn };
  }

  it("Markup: Knopf mit aria-pressed und Namen, gedrückt in Gefahrenfarbe", () => {
    assert.match(html, /<button id="halt-btn" type="button" aria-pressed="false" aria-label="Alles stoppen"/);
    assert.match(html, /#halt-btn\[aria-pressed="true"\]/);
  });

  it("Klick fragt das Backend, der Knopf zeigt erst den bestätigten Zustand", () => {
    const calls = [];
    const { hud, btn } = hudWithHalt((halted) => calls.push(halted));
    assert.equal(btn.attrs["aria-pressed"], "false");
    btn.click();
    assert.deepEqual(calls, [true]);
    assert.equal(btn.attrs["aria-pressed"], "false", "ohne halt_state bleibt der Knopf, wie er war");
    hud.setHalt({ type: "halt_state", halted: true });
    assert.equal(btn.attrs["aria-pressed"], "true");
    assert.equal(btn.attrs["aria-label"], "Weitermachen");
    btn.click();
    assert.deepEqual(calls, [true, false]);
    hud.setHalt({});                 // ohne Angabe bleibt der Zustand
    assert.equal(btn.attrs["aria-pressed"], "true");
    hud.setHalt({ halted: false });
    assert.equal(btn.attrs["aria-label"], "Alles stoppen");
  });

  it("app.js schickt stop_all/resume_all und reicht halt_state an den HUD", () => {
    assert.match(appSrc, /onHalt: \(halted\) => send\(\{ type: halted \? "stop_all" : "resume_all" \}\)/);
    assert.match(appSrc, /data\.type === "halt_state"\) \{\s*hud\?\.setHalt\(data\);/);
  });
});

describe("Drag-Regionen: nur die Titelleiste zieht das Fenster (Befund 2026-11-22)", () => {
  // Eine Drag-Region schluckt unter Windows echte Klicks und das Mausrad. Auf html/body lag sie über allen
  // Seitenpanels und dem Chat-Verlauf, synthetische CDP-Klicks merkten davon nichts.
  const dragSelectors = (src) => [...withoutComments(src).matchAll(/([^{}]+)\{[^}]*-webkit-app-region:\s*drag/g)]
    .map((m) => m[1].trim());
  it("index.html: drag nur an .top-bar, deren Kinder sind no-drag", () => {
    assert.deepEqual(dragSelectors(html), [".top-bar"]);
    assert.match(html, /\.top-bar-left > \*, \.top-bar-right > \*\{-webkit-app-region:no-drag;\}/);
  });
  it("setup.html: drag nur am Kopf", () => {
    assert.deepEqual(dragSelectors(setupHtml), ["header"]);
  });
});
