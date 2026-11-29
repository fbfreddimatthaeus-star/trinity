"use strict";

// Seiten-Panels der linken Leiste (2026-09-23, Aufgaben 1-4). Statische
// Quellcode-Analyse wie dashboard-redesign.test.js — kein Browser nötig; das
// echte Verhalten ist per Playwright/CDP gegen das laufende Electron geprüft
// (STATUS.md 2026-09-23).

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const ROOT = path.join(__dirname, "..");
const read = (rel) => fs.readFileSync(path.join(ROOT, rel), "utf-8");
const html = read("renderer/index.html");
const app = read("renderer/app.js");
const preload = read("preload.js");
const mainJs = read("main.js");
const PANEL_FILES = ["renderer/panels.js", "renderer/panel-models.js", "renderer/panel-connect.js", "renderer/panel-skills.js", "renderer/panel-goals.js", "renderer/panel-learning.js", "renderer/panel-timeline.js", "renderer/panel-graph.js", "renderer/panel-extensions.js", "renderer/panel-discover.js", "renderer/panel-wallet.js", "renderer/panel-sleep.js", "renderer/panel-languages.js", "renderer/panel-junior.js", "renderer/panel-workflows.js", "renderer/panel-traces.js", "renderer/panel-ops.js", "renderer/panel-health.js", "renderer/panel-agents.js"];
const panelSources = Object.fromEntries(PANEL_FILES.map((f) => [f, read(f)]));
const allPanels = Object.values(panelSources).join("\n");

function railButtons() {
  const start = html.indexOf('<aside class="rail" id="rail-left">');
  const rail = html.slice(start, html.indexOf("</aside>", start));
  // der Kompakt-Schalter unten ist ein Knopf der Sidebar selbst, kein Panel; nav2-only = Prototyp-Einträge der
  // navigation_v2 ohne eigenes Panel (navigation-v2.test.js prüft sie)
  return [...rail.matchAll(/<button[^>]*class="rail-btn[^"]*"[^>]*>/g)].map((m) => m[0])
    .filter((b) => !/id="rail-compact-btn"/.test(b) && !/nav2-only/.test(b));
}

describe("index.html — jeder Rail-Button öffnet ein Panel", () => {
  it("alle Buttons der linken Leiste haben data-panel (kein toter Knopf mehr) — außer Workspace = Build-Mode", () => {
    const buttons = railButtons();
    assert.equal(buttons.length, 22, "Meldungen, Workspace, Agenten, Skills, Junior, Ziele, Schlaf, Lernen, Zeitleiste, Zusammenhänge, Workflows, Models, Wallet, Memory, Traces, Entdecken, Add-ons, Settings, Identity, Connections, Privacy, Sprachen");
    for (const b of buttons.filter((b) => !/id="workspace-btn"/.test(b))) assert.match(b, /data-panel="[a-z]+"/, b);
  });

  it("Workspace (Anhang E.1) schaltet den Build-Mode über denselben Pfad wie der Build-Tab", () => {
    assert.ok(railButtons().some((b) => /id="workspace-btn"[^>]*aria-pressed="false"/.test(b)));
    assert.match(app, /workspaceBtn\?\.addEventListener\("click", \(\) => \(window\.TrinityBuilder\?\.isOpen\(\) \? closeBuilderMode\(\) : openBuilderMode\(\)\)\)/);
    assert.match(app, /if \(!enabled && workspaceBtn\) workspaceBtn\.hidden = true/);
  });

  it("die Panel-IDs sind genau die registrierten Panels", () => {
    const ids = railButtons().filter((b) => /data-panel=/.test(b)).map((b) => b.match(/data-panel="([a-z]+)"/)[1]).sort();
    assert.deepEqual(ids, ["agents", "connect", "discover", "extensions", "goals", "graph", "identity", "junior", "languages", "learning", "memory", "models", "notices", "privacy", "settings", "skills", "sleep", "timeline", "traces", "wallet", "workflows"]);
    for (const id of ids) {
      assert.match(allPanels, new RegExp(`register\\(\\s*"${id}"`), `Panel ${id} ist nicht registriert`);
    }
  });

  it("der aktive Eintrag ist Text mit Akzentpunkt, ohne Glow (Nocturne, 2026-11-16), und hat aria-pressed", () => {
    assert.match(html, /--active:#9184D9/);
    assert.match(html, /\.rail-btn\.active\{[^}]*color:var\(--text\)/);
    assert.match(html, /\.rail-btn\.active::after\{[^}]*background:var\(--accent\)/);
    assert.ok(!/\.rail-btn\.active\{[^}]*box-shadow/.test(html), "kein Glow");
    assert.ok(!/#00d4ff|0,\s*212,\s*255/i.test(html.replace(/<!--[\s\S]*?-->/g, "")), "kein Cyan mehr im HUD");
    assert.match(panelSources["renderer/panels.js"], /classList\.toggle\("active", active\)/);
    assert.match(panelSources["renderer/panels.js"], /setAttribute\("aria-pressed"/);
  });

  it("das Panel ist no-drag (sonst wären Eingaben/Klicks im rahmenlosen Fenster tot)", () => {
    assert.match(html, /#side-panel\{[^}]*-webkit-app-region:no-drag/);
  });

  it("lädt die Panel-Skripte nach builder-view.js und vor app.js", () => {
    const at = (src) => html.indexOf(`src="${src}"`);
    assert.ok(at("builder-view.js") < at("panels.js"));
    for (const f of ["panel-models.js", "panel-connect.js", "panel-skills.js", "panel-goals.js", "panel-wallet.js", "panel-sleep.js", "panel-learning.js", "panel-timeline.js", "panel-graph.js", "panel-extensions.js", "panel-languages.js", "panel-junior.js", "panel-traces.js", "panel-ops.js", "panel-health.js", "panel-workflows.js", "panel-agents.js"]) {
      assert.ok(at("panels.js") < at(f) && at(f) < at("app.js"), f);
    }
  });

  it("CSP: das HUD spricht nur ws://localhost:8765 (nicht Connect auf 8766), blob:/data: nur für eigene 3D-Modelle (E.6)", () => {
    assert.match(html, /connect-src ws:\/\/localhost:8765 blob: data:;/);
    assert.ok(!/8766/.test(html.match(/Content-Security-Policy"[^>]*>/)[0]));
  });
});

describe("Panels — Sicherheits- und Stil-Disziplin", () => {
  for (const [file, src] of Object.entries(panelSources)) {
    it(`${file}: nie innerHTML/eval/document.write`, () => {
      assert.ok(!/\.innerHTML\s*=/.test(src));
      assert.ok(!/\beval\s*\(/.test(src));
      assert.ok(!/new\s+Function\s*\(/.test(src));
      assert.ok(!/document\.write\s*\(/.test(src));
    });
  }

  it("jeder in panel-*.js benutzte P.<helfer> wird von panels.js exportiert", () => {
    const exported = panelSources["renderer/panels.js"].match(/window\.TrinityPanels = \{([^}]+)\}/)[1].split(",").map((s) => s.trim());
    for (const file of ["renderer/panel-models.js", "renderer/panel-connect.js", "renderer/panel-skills.js", "renderer/panel-goals.js", "renderer/panel-wallet.js", "renderer/panel-sleep.js", "renderer/panel-learning.js", "renderer/panel-timeline.js", "renderer/panel-graph.js", "renderer/panel-extensions.js", "renderer/panel-languages.js", "renderer/panel-junior.js", "renderer/panel-traces.js", "renderer/panel-ops.js", "renderer/panel-health.js", "renderer/panel-workflows.js", "renderer/panel-agents.js"]) {
      const used = new Set([...panelSources[file].matchAll(/\bP\.([a-zA-Z]+)\b/g)].map((m) => m[1]));
      for (const name of used) assert.ok(exported.includes(name), `${file} nutzt P.${name}, panels.js exportiert es nicht`);
    }
  });

  it("Privacy (Anhang E.1) ist ein echtes Panel, nur lesend — keine Schalter, kein settings_update", () => {
    const src = panelSources["renderer/panels.js"];
    assert.ok(!/register\("privacy", comingSoon\(/.test(src));
    const privacy = src.slice(src.indexOf('register("privacy"'), src.indexOf("function register(id, def)"));
    assert.match(privacy, /type: "privacy_get"/);
    assert.match(privacy, /type: "privacy_open_doc"/);
    assert.ok(!/settings_update|switchInput/.test(privacy), "Privacy ändert nichts");
  });

  it("Backup im Privacy-Panel (27.5): Liste beim Öffnen, Wiederherstellen nur nach Rückfrage durch Electron Main", () => {
    const src = panelSources["renderer/panels.js"];
    const privacy = src.slice(src.indexOf('register("privacy"'), src.indexOf("function register(id, def)"));
    assert.match(privacy, /messages: \["privacy_info", "backup_list", "backup_result", "function_test_result", "confirm_cancelled"\]/);
    assert.match(privacy, /type: "backup_list"/);
    assert.match(privacy, /type: "backup_create"/);
    assert.match(privacy, /type: "backup_check"/);
    // Marketplace 3b: kein confirm-Flag mehr — das Backend antwortet mit confirm_offer (Stufe B, Dialog in Electron Main)
    const restore = privacy.slice(privacy.indexOf('text: "Wiederherstellen"'));
    assert.match(restore, /ctx\.send\(\{ type: "backup_restore", name: b\.name, areas: r\.chosenAreas\(\) \}\)/);
    assert.ok(!/confirm: true/.test(privacy), "das Panel bestätigt nie selbst");
    assert.match(privacy, /data\.action === "backup_restore"\) status\(r\.backupStatus, "Abgebrochen\."\)/);
    // Bereiche im Panel = Bereiche im Backend (27.5: einzelne Bereiche gezielt sichern und wiederherstellen)
    const ids = [...privacy.matchAll(/\["(\w+)", "[^"]+"\]/g)].map((m) => m[1]);
    assert.deepEqual(ids, ["vault", "memory", "settings", "extensions", "config"]);
  });

  it("Datenübersicht (44): Speicherorte, Übertragungen, Freigaben, Migrationsprüfung — nur lesen, nur als Text", () => {
    const src = panelSources["renderer/panels.js"];
    const privacy = src.slice(src.indexOf('register("privacy"'), src.indexOf("function register(id, def)"));
    for (const title of ["Datenarten und Speicherorte", "Übertragungen nach außen", "Aktive Freigaben"]) assert.ok(privacy.includes(`section("${title}"`), title);
    assert.match(privacy, /derived: withDerived\.checked/, "abgeleitete Daten nur auf Wunsch");
    assert.ok(!/withDerived\.checked = true/.test(privacy), "Standard: nicht mitsichern");
    assert.match(privacy, /type: "backup_plan", name: b\.name/);
    assert.match(privacy, /type: "function_test"/);
    assert.match(privacy, /data\.check_after/);
    assert.ok(!/\.preview|payload_sha256/.test(privacy), "Übertragungen ohne Inhalte");
    assert.ok(!/innerHTML/.test(privacy));
  });

  it("Memory Explorer (27.2): Suche über das Backend, Löschen nur nach Rückfrage des Backends", () => {
    const src = panelSources["renderer/panels.js"];
    const memory = src.slice(src.indexOf("const memoryExplore ="), src.indexOf("// Meldungen — aktive Systemmeldungen"));
    // 2026-11-21: dazu die Antworten der Wissenszentrale (Zieldatei 40, test/knowledge.test.js)
    assert.match(memory, /messages: \["memory_info", "memory_entries", "memory_note", "memory_result", "context_info", "area_error", "confirm_cancelled",\s*"knowledge_info"/);
    assert.match(memory, /type: "memory_explore"/);
    assert.match(memory, /type: "memory_note_read"/);
    assert.match(memory, /action: "edit_fact"/);
    assert.match(memory, /current\.agents/, "PE-5: Zugriff je Agent aus dem Backend");
    assert.match(memory, /r\.access\.textContent = /, "als Text, nie als HTML");
    // Marketplace 3b: die Rückfrage stellt das Backend (confirm_offer, Stufe A), das Panel schickt nie confirm: true
    const ask = memory.slice(memory.indexOf("function memoryConfirmDelete"), memory.indexOf("function memoryAreaRow"));
    assert.match(ask, /ctx\.send\(\{ type: "memory_change", \.\.\.payload \}\);/);
    assert.ok(!/confirm: true/.test(memory) && !/window\.confirm\(/.test(ask), "das Panel bestätigt nie selbst");
    // jedes Löschen läuft über denselben Weg
    const deletes = [...memory.matchAll(/action: "delete_\w+"/g)];
    assert.equal(deletes.length, 3);
    for (const m of deletes) assert.match(memory.slice(Math.max(0, m.index - 200), m.index), /memoryConfirmDelete\(/);
    // gesucht wird auf Enter oder Knopf, nicht bei jedem Tastendruck
    assert.ok(!/addEventListener\("input"/.test(memory));
  });

  it("Memory Explorer (36.4/36.5): Status, Bestätigung, Datenklasse, Verwendung und alte Fassungen", () => {
    const src = panelSources["renderer/panels.js"];
    const row = src.slice(src.indexOf("function memoryFactRow"), src.indexOf("function memoryNoteRow"));
    assert.match(row, /action: "confirm_fact", text: fact\.text/);
    assert.match(row, /action: "set_fact_meta", text: fact\.text/);
    for (const field of ['"status"', '"data_class"', "valid_until:", "use: on"]) assert.ok(row.includes(field), field);
    // „Zurück“ auf eine alte Fassung ist eine Korrektur, kein eigener Weg am Backend vorbei
    const back = row.slice(row.indexOf('text: "Zurück"'));
    assert.match(back, /action: "edit_fact", old: fact\.text, new: v\.text/);
    assert.match(row, /"unbestätigt"/, "unbestätigt bleibt sichtbar (36.4)");
    assert.ok(!/innerHTML/.test(row), "Fakten nur als Text");
  });

  it("Lebensbereiche (37, 2026-11-21): verwalten ohne Löschen, Zusammenlegen und Verschieben nur nach Rückfrage", () => {
    const src = panelSources["renderer/panels.js"];
    const memory = src.slice(src.indexOf("const memoryExplore ="), src.indexOf("// Meldungen — aktive Systemmeldungen"));
    const areas = memory.slice(memory.indexOf("function memoryAreaRow"), memory.indexOf("function memoryFactRow"));
    assert.match(areas, /type: "areas_save", items: \[\{ id: area\.id, label: label\.value, enabled: true \}\]/);
    assert.match(areas, /enabled: false/, "abschalten statt löschen");
    assert.ok(!/delete|remove/i.test(areas.replace(/removeChild/g, "")), "kein Löschen von Bereichen (37.2)");
    // Marketplace 3b: Zusammenlegen und Verschieben vertraulicher Fakten fragt das Backend (confirm_offer)
    const merge = areas.slice(areas.indexOf("const merge ="));
    assert.match(merge, /ctx\.send\(\{ type: "area_merge", source: area\.id, target: target\.value \}\)/);
    assert.ok(!/area_confirm|pendingMove/.test(memory), "keine eigene Rückfrage mehr im Panel");
    const handler = memory.slice(memory.indexOf('data.type === "confirm_cancelled"'), memory.indexOf('if (data.type === "memory_result") {'));
    assert.match(handler, /data\.action === "memory_change" \|\| data\.action === "area_merge"\) memoryExplore\(ctx\)/,
      "abgebrochen: die Auswahl springt auf den gespeicherten Stand");
    const row = src.slice(src.indexOf("function memoryFactRow"), src.indexOf("function memoryNoteRow"));
    assert.match(row, /area\.addEventListener\("change", \(\) => setMeta\(\{ area: area\.value \}\)\)/);
    assert.ok(!/confirm: true/.test(row), "die Zeile selbst bestätigt nie");
    assert.match(memory, /ctx\.send\(\{ type: "context_get" \}\)/, "Bereiche kommen mit context_info");
    assert.ok(!/innerHTML/.test(areas), "Namen nur als Text");
  });
});

describe("Panels — WebSocket-Vertrag { type: \"feature_name\", ... }", () => {
  const sent = [...allPanels.matchAll(/send\(\{\s*type:\s*"([a-z_]+)"/g)].map((m) => m[1]);
  const backend = fs.readFileSync(path.join(ROOT, "..", "backend", "main.py"), "utf-8");

  it("jede gesendete Nachricht hat einen Handler im Backend", () => {
    assert.ok(sent.length >= 15);
    for (const type of new Set(sent)) {
      assert.match(backend, new RegExp(`"${type}":\\s*"_ws_`), `Backend-Handler für ${type} fehlt`);
    }
  });

  it("app.js reicht jede WS-Nachricht an die Panels weiter und meldet Reconnects", () => {
    assert.match(app, /window\.TrinityPanels\?\.create\(/);
    assert.match(app, /panels\?\.handleMessage\(data\)/);
    assert.match(app, /panels\?\.onConnected\(\)/);
  });
});

describe("Models/Connect/Skills — IPC und Inhalte", () => {
  it("Keys werden per IPC gespeichert, nie per WebSocket", () => {
    assert.match(preload, /saveProviderSettings: \(patch\) => ipcRenderer\.invoke\("save-provider-settings", patch\)/);
    assert.match(mainJs, /ipcMain\.handle\("save-provider-settings"/);
    assert.match(mainJs, /buildProviderPatch\(input, settingsIO\.loadSettings\(\)\)/);
    assert.ok(!/api_key/.test(panelSources["renderer/panel-models.js"].match(/ctx\.send\([^)]*\)/g).join("")));
  });

  it("Key-Eingabe ist ein Passwortfeld mit Anzeigen-Knopf, Test und Speichern", () => {
    const src = panelSources["renderer/panel-models.js"];
    assert.match(src, /type: "password"/);
    assert.match(src, /text: "Anzeigen"/);
    assert.match(src, /type: "provider_test"/);
    assert.match(src, /type: "providers_reload"/);
  });

  it("Modell-Feld: Vorschläge vom Anbieter und Hinweis bei unbekanntem Namen (B-a, 2026-09-26)", () => {
    const src = panelSources["renderer/panel-models.js"];
    assert.match(src, /type: "provider_models", provider: p\.name/);
    assert.match(src, /"provider_models_result"/);
    assert.match(src, /h\("datalist", \{ attrs: \{ id: listId \} \}\)/);
    assert.match(src, /list: listId/);
    assert.match(src, /bietet \$\{field\.label\} nicht an/);
    // Nur mit gespeichertem Key fragen — ohne Key gäbe es nur eine Fehlermeldung.
    assert.match(src, /else if \(p\.key_set && p\.sdk_available\) ctx\.send\(\{ type: "provider_models"/);
  });

  it("Models-Panel: Modell je Aufgabe mit gesperrten Zielen samt Grund (Kriterium 4, 2026-11-07)", () => {
    const src = panelSources["renderer/panel-models.js"];
    assert.match(src, /P\.section\("Modell je Aufgabe"/);
    assert.match(src, /opt\.disabled = !o\.available/);
    assert.match(src, /type: "routing_set", task: c\.task, provider, model/);
    assert.match(src, /"routing_saved"/);
    assert.ok(!/nur in config\/settings\.json gespeichert/.test(src), "alter Hinweis zum Klartext-Speicher ist weg");
  });

  it("Models-Panel E.3: Betriebsmodell lesend und getrennt, drei Status je Dienst, letzter Test (2026-11-14)", () => {
    const src = panelSources["renderer/panel-models.js"];
    assert.match(src, /P\.section\("Betriebsmodell", \[opmode\]\),\s+P\.section\("Routing-Präferenz", \[mode\]\),\s+P\.section\("Status je Dienst", \[services\]\)/);
    assert.ok(!/P\.section\("Routing-Modus"/.test(src), "der alte Name verwischt Betriebsmodell und Präferenz");
    assert.match(src, /mixed: \["Gemischt", "warn"/);
    assert.match(src, /OP_MODES\[info\.operating_mode\] \|\| NOT_CHOSEN/);   // leer heißt „nicht gewählt“, nie „Lokal“
    assert.ok(!/operating_mode[^\n]*ctx\.send|ctx\.send\([^)]*operating_mode/.test(src), "Betriebsmodell wird hier nur angezeigt");
    assert.match(src, /\[\["reachable", "Erreichbar"\], \["configured", "Eingerichtet"\], \["capable", "Darf"\]\]/);
    assert.match(src, /st\.ok === true \? "on" : st\.ok === false \? \(part === "reachable" \? "err" : "warn"\) : "off"/);
    // service_status nach einem Test zeichnet nur die Statuskarten neu (getippte Keys bleiben)
    assert.match(src, /if \(data\.type === "service_status"\) \{[\s\S]{0,300}renderServices\(\);\s+return;/);
    // Befund Oberfläche 2026-11-22: der Display-Broadcast (_service_status_loop) hat keine services-Liste und darf die Karten nicht leeren
    assert.match(src, /if \(data\.type === "service_status"\) \{[\s\S]{0,150}if \(!Array\.isArray\(data\.services\)\) return;/);
    assert.match(src, /"provider_test_result", "service_status"/);
    assert.match(src, /const t = p\.last_test;/);
    // je Aufgabe und Kette: Ort, Herkunft, Grund, Rückfall
    assert.match(src, /\$\{c\.location\} · \$\{c\.origin === "eigene" \? "deine Wahl" : "Voreinstellung"\} · Rückfall/);
    assert.match(src, /const where = e\.location \? `\[\$\{e\.location\}\] ` : "";/);
    assert.match(src, /text: `Warum: \$\{c\.reason\}`/);
  });

  it("Privacy-Panel benennt das Betriebsmodell wie das Setup, leer heißt „Nicht gewählt“ (2026-11-14)", () => {
    const src = panelSources["renderer/panels.js"];
    assert.match(src, /\{ local: "Lokal", mixed: "Gemischt", cloud: "Cloudbasiert" \}\[data\.operating_mode\] \|\| "Nicht gewählt"/);
    assert.ok(!/hybrid: "Hybrid", cloud: "Cloud"/.test(src));
  });

  it("Models-Panel: Bild- und Embedding-Modell auf Knopfdruck laden, mit Fortschritt (2026-11-11)", () => {
    const src = panelSources["renderer/panel-models.js"];
    assert.match(src, /if \(local\[key\] && local\[key\]\.model\) refs\.local\.append\(\.\.\.modelRows\(ctx, key, local\[key\]\)\)/);
    assert.match(src, /vision: \["Bild-Analyse lokal",/);
    assert.match(src, /embedding: \["Gedächtnis-Suche lokal",/);
    assert.match(src, /ctx\.send\(\{ type: "model_pull", model: v\.model \}\)/);
    assert.match(src, /"model_pull_started", "model_pull_progress", "model_pull_done", "model_assigned"\]/);
    // nur die eigenen Downloads (auch das empfohlene Modell): Fortschritt anderer Modelle gehört dem Setup
    assert.match(src, /local\[k\]\.recommended\.model === data\.model\)\)\);\s+if \(!key\) return;/);
    // empfohlenes Bildmodell: wechseln, wenn installiert, sonst laden
    assert.match(src, /if \(rec\.installed\) return ctx\.send\(\{ type: "model_assign", role: "vision", model: rec\.model \}\);/);
    assert.match(src, /ctx\.send\(\{ type: "providers_get" \}\);   \/\/ neu zeichnen/);
    assert.ok(!/vision_model_set/.test(src));
  });

  it("Models-Panel: jedes Ollama-Modell laden und einer Rolle zuweisen (2026-11-17)", () => {
    const src = panelSources["renderer/panel-models.js"];
    assert.match(src, /const ROLES = \[\["primary", "Hauptmodell"\], \["fallback", "Rückfall"\], \["code", "Code"\], \["vision", "Bilder"\]\];/);
    assert.match(src, /\.\.\.roleRows\(ctx, local\)/);
    assert.match(src, /refs\.local\.append\(\.\.\.catalogRows\(ctx, local\)\)/);
    assert.match(src, /ctx\.send\(\{ type: "model_assign", role, model: select\.value \}\)/);
    assert.match(src, /ctx\.send\(\{ type: "model_pull", model \}\)/);
    assert.match(src, /maxlength: "100"|maxlength: 100|maxLength = 100/);
    // eigene Downloads aus Katalog und freiem Feld: nach dem Laden neu zeichnen, damit das Modell in den Rollen steht
    assert.match(src, /data\.type\.startsWith\("model_pull_"\) && pullingNames\.has\(data\.model\)/);
    assert.match(src, /data\.type === "model_assigned"/);
    assert.ok(!/\.innerHTML\s*=/.test(src));
  });

  it("Sprachen-Panel: Auswahl speichert stt.languages, Stimmen auf Knopfdruck, aus Settings erreichbar (2026-11-12)", () => {
    const src = panelSources["renderer/panel-languages.js"];
    assert.match(src, /P\.register\("languages", \{/);
    assert.match(src, /ctx\.send\(\{ type: "languages_set", languages: rows\.filter\(\(r\) => r\.enabled\)\.map\(\(r\) => r\.code\) \}\)/);
    assert.match(src, /ctx\.send\(\{ type: "piper_voice_get", voice: voice\.id \}\)/);
    assert.match(src, /messages: \["languages_info", "languages_saved", "piper_voice_progress", "piper_voice_done"\]/);
    assert.match(src, /if \(!row\) return;                                   \/\/ eine Stimme aus dem Setup/);
    assert.match(panelSources["renderer/panels.js"], /text: "Sprachen und Stimmen …", on: \{ click: \(\) => ctx\.openPanel\("languages"\) \}/);
  });

  it("Connect-Panel: Kopieren per IPC, Geräte entfernen, Live-Feed", () => {
    const src = panelSources["renderer/panel-connect.js"];
    assert.match(preload, /copyToClipboard: \(text\) => ipcRenderer\.invoke\("copy-to-clipboard", text\)/);
    assert.match(src, /copyToClipboard/);
    assert.match(src, /type: "connect_remove_device"/);
    assert.match(src, /"connect_message"/);
  });

  it("Skills-Panel: Slider 5 min – 8 h, drei Tiefen, Fortschritt, Abbrechen, Skill-Karte", () => {
    const src = panelSources["renderer/panel-skills.js"];
    assert.match(src, /DURATIONS = \[5,[^\]]*480\]/);
    assert.match(src, /\["shallow", "oberflächlich"\], \["standard", "standard"\], \["deep", "tief"\]/);
    assert.match(src, /type: "learn_start"/);
    assert.match(src, /type: "learn_cancel"/);
    assert.match(src, /class: "sp-progress"/);
    assert.match(src, /P\.icon\("graduation-cap", \{ size: 14 \}\), `Skill erworben: /);
    for (const action of ["skill_details", "skill_activate", "skill_delete"]) assert.match(src, new RegExp(`type: "${action}"`));
  });

  it("Skills-Panel E.4: erlaubte Quellen, Betriebsmodell, Ergebnisart, Einschätzung mit Unsicherheiten (2026-11-14)", () => {
    const src = panelSources["renderer/panel-skills.js"];
    // dieselben Schlüssel wie SOURCE_KINDS / MODES / RESULT_TYPES im LearnAgent
    for (const key of ["wikipedia", "fach", "web", "perplexity", "settings", "local", "summary", "plan", "glossary", "exercises", "report"]) {
      assert.match(src, new RegExp(`\\["${key}", "`), key);
    }
    assert.match(src, /sources, mode: mode\.value, result_type: result\.value/);
    assert.match(src, /if \(!sources\.length\) return P\.status\(formLine, "Bitte mindestens eine Quelle erlauben\."/);
    assert.match(src, /"aria-label": `Quelle \$\{label\}`/);
    for (const label of ["Betriebsmodell", "Ergebnis"]) assert.match(src, new RegExp(`"aria-label": "${label}"`));
    for (const text of ["Einschätzung", "Unsicherheiten", "Widersprüche", "Unsicher:", "keine zusätzlichen Rechte"]) assert.ok(src.includes(text), text);
  });

  it("Ziele-Panel E.5: geplant, Priorität, Erinnerung, Ruhezeiten, messbares Ergebnis und letzte Aktivität (2026-11-14)", () => {
    const src = panelSources["renderer/panel-goals.js"];
    assert.match(src, /planned: start\.value === "planned"/);
    assert.match(src, /\["planned", "erst planen"\]/);
    assert.match(src, /type: "goal_update", slug: goal\.slug, priority: priority\.value, review_hours: review\.value/);
    assert.match(src, /type: "goal_quiet_set", start: Number\(quietStart\.value\), end: Number\(quietEnd\.value\)/);
    assert.match(src, /status: "planned"/);
    for (const text of ["Messbares Ergebnis", "Letzte Aktivität", "Priorität", "Ruhezeiten", "Starten"]) assert.ok(src.includes(text), text);
    assert.match(src, /h\("details", \{ class: "goal-more" \}/);
    assert.match(html, /\.goal-more>summary\{/);
  });

  it("Erweiterungen-Panel: Rechte vor dem Aktivieren, Fingerabdruck mitschicken, Farben nur als Hex (2026-11-07)", () => {
    const src = panelSources["renderer/panel-extensions.js"];
    assert.match(src, /line\("Rechte"/);
    assert.match(src, /line\("Datenzugriffe"/);
    assert.match(src, /line\("Netzwerk"/);
    assert.match(src, /text: item\.content\.join\("\\n"\)/);           // Inhalt vor dem Aktivieren sichtbar
    assert.match(src, /displaces\.length \? "Stattdessen verwenden …" : "Aktivieren …"/);
    // Marketplace 4a (ADR 0005): ruhende Module, Grund sichtbar, „Stattdessen verwenden“ erst nach der Vorschau
    assert.match(src, /blocked: \["ruht", "warn"\]/);
    assert.match(src, /needs_decision: \["bitte wählen", "warn"\]/);
    assert.match(src, /if \(item\.reason\) body\.push/);
    assert.match(src, /choose: displaces\.length > 0/);
    // Marketplace 3b/4b: jede Rückfrage stellt das Backend (confirm_offer mit Nonce), das Panel schickt die Bitte direkt
    assert.doesNotMatch(src, /confirming/);
    assert.match(src, /text: "Löschen …", on: \{ click: send\(\{ type: "extension_delete", id: item\.id \}\) \}/);
    assert.match(src, /send\(\{ type: "extension_delete", id: item\.id, with_data: true \}\)/);
    // Marketplace 4c: mitgelieferte Module nur abschalten, nie löschen; „defekt“ ohne Aktivieren; Hinweis unsigniert
    assert.match(src, /broken: \["defekt", "err"\]/);
    assert.match(src, /if \(!UNUSABLE\.includes\(item\.status\) && \(!live \|\| displaces\.length\)\)/);
    assert.match(src, /if \(!item\.bundled\) \{\s+buttons\.push\(h\("button", \{ class: "sp-btn danger", type: "button", text: "Löschen …"/);
    assert.match(src, /if \(!item\.bundled && item\.data && item\.data\.files\)/);
    assert.match(src, /if \(item\.unsigned\) body\.push\(h\("div", \{ class: "sp-status warn", text: "unsigniert \(Entwicklung\)" \}\)\)/);
    assert.match(src, /send\(\{ type: "extension_activate", id: item\.id, fingerprint: item\.fingerprint/);
    assert.match(src, /send\(\{ type: "extension_rollback", id: item\.id \}\)/);
    // Marketplace 6 (§11.1): ein wartendes Update aktiviert genau seinen Stand, choose nur bei einem abgelösten Halter
    assert.match(src, /text: `Update auf \$\{update\.version\} übernehmen …`/);
    assert.match(src, /send\(\{ type: "extension_activate", id: item\.id, fingerprint: update\.fingerprint, choose: updateDisplaces\.length > 0 \}\)/);
    assert.match(src, /ctx\.send\(\{ type: "extension_install", file: name \}\)/);
    assert.match(src, /String\(data\.action \|\| ""\)\.startsWith\("extension_"\)/);
    for (const action of ["extensions_get", "extension_deactivate", "extension_delete"]) assert.match(src, new RegExp(`type: "${action}"`));
    // Marketplace 5a: Farben setzt nur noch appearance.js (appearance.theme), das Panel färbt nichts selbst
    assert.doesNotMatch(src, /applyTheme|setProperty|theme_vars/);
    // Live-Prüfung 2026-11-07: die Variablen stehen auf #panel — auf <html> gesetzt änderte sich nichts sichtbar
    assert.match(html, /#panel\{\s*--bg:/);
    assert.match(read("renderer/app.js"), /window\.TrinityAppearance\?\.apply\(document, value, "#panel"\)/);
    assert.match(src, /onConnected\(ctx\) \{\s*ctx\.send\(\{ type: "extensions_get" \}\)/);
  });
});

describe("Meldungen (Anhang E.7, 2026-11-14)", () => {
  const src = panelSources["renderer/panels.js"];

  it("Präferenzen gehen über eine eigene WS-Nachricht, nicht über das Settings-Panel", () => {
    assert.match(src, /prefSelect\("Im Chat zeigen", NOTICE_SHOW, "min_priority"\)/);
    assert.match(src, /prefSelect\("An Telegram weiterleiten", NOTICE_TELEGRAM, "telegram_priority"\)/);
    assert.match(src, /ctx\.send\(\{ type: "notices_prefs_set", \[key\]: el\.value \}\)/);
    assert.match(src, /const NOTICE_TELEGRAM = \[\["aus", "aus"\]/); // Standard und erste Wahl: nichts nach außen
    assert.doesNotMatch(src, /"notices\.(min|telegram)_priority"/);
  });

  it("Verlauf zeigt Priorität und Kategorie, lädt bei neuen Einträgen neu und hat Leer-Zustände", () => {
    assert.match(src, /messages: \["notices_list", "notices_prefs_result", "system_notice", "system_notice_clear", "notice_logged"\]/);
    assert.match(src, /badges\.push\(badge\(n\.priority, PRIORITY_KIND\[n\.priority\]/);
    assert.match(src, /badges\.push\(badge\(categories\[n\.category\]/);
    assert.match(src, /items\.slice\(0, MAX_NOTICE_CARDS\)/);
    assert.match(src, /"Keine Meldungen in dieser Kategorie\."/);
  });

  it("leise Meldungen landen in der Activity, Rückfragen nie", () => {
    assert.match(app, /if \(data\.quiet && !Array\.isArray\(data\.choices\)\) \{ hud\?\.onActivity\(data\); return; \}/);
  });

  it("38 (2026-11-21): Hinweise zeigen Grund, Ablauf und Bündel, Rückmeldung nur für Hinweise", () => {
    assert.match(src, /`Ausgelöst: \$\{n\.reason\}`/);
    assert.match(src, /`Grundlage: \$\{n\.basis\}`/);
    assert.match(src, /if \(n\.expired\) badges\.push\(badge\("abgelaufen"/);
    assert.match(src, /if \(n\.count > 1\) badges\.push\(badge\(`×\$\{n\.count\}`/);
    assert.match(src, /const rate = n\.id && n\.category === "hinweis"/);
    assert.match(src, /ctx\.send\(\{ type: "notice_feedback", id: n\.id, value: v \}\)/);
  });

  it("38.5: zentrale Pause, Aus, Stimme, Ruhezeiten, Höchstzahl und Themen über proactive_set", () => {
    assert.match(src, /\{ type: "proactive_set", enabled: false \}/);
    assert.match(src, /\{ type: "proactive_set", enabled: true, pause_hours: Number\(mode\.value\) \}/);
    assert.match(src, /ctx\.send\(\{ type: "proactive_set", quiet_hours: quiet\.value \}\)/);
    assert.match(src, /ctx\.send\(\{ type: "proactive_set", max_per_day: Number\(maxDay\.value\) \}\)/);
    assert.match(src, /ctx\.send\(\{ type: "proactive_set", speak: on \}\)/);
    assert.match(src, /r\.ctx\.send\(\{ type: "proactive_set", muted: \[\.\.\.muted\] \}\)/);
    assert.match(src, /setProactivePrefs\(data\.proactive\);\s*return;/);  // auch nach dem Speichern aktuell
    assert.match(src, /attrs: \{ disabled: "" \}/);                           // "pausiert" nur Anzeige
  });
});

describe("Kontakte in Connections (Anhang E.2, 2026-11-14)", () => {
  const src = panelSources["renderer/panel-connect.js"];

  it("lädt, speichert und löscht über eigene WS-Nachrichten, Löschen nur nach Bestätigung", () => {
    assert.match(src, /"contacts_list", "contact_saved", "contact_deleted"\]/);
    assert.match(src, /ctx\.send\(\{ type: "contacts_get" \}\)/);
    assert.match(src, /type: "contact_save", name: name\.value\.trim\(\)/);
    assert.match(src, /if \(!window\.confirm\(`Kontakt „\$\{c\.name\}“ löschen\?[^`]*`\)\) return;\s*P\.status\(line, "Lösche …"\);\s*ctx\.send\(\{ type: "contact_delete", slug: c\.slug \}\)/);
  });

  it("Geräte sind nur Verweise, Zugriff bleibt keiner, fremde Trinity-Instanzen sind geplant", () => {
    assert.match(src, /Nur ein Verweis, er gibt keine Rechte/);
    assert.match(src, /Zugriff: \$\{c\.access \|\| "keiner"\}/);
    assert.match(src, /P\.section\("Trinity anderer Personen", \[[\s\S]*?\], P\.badge\("geplant", "off"\)\)/);
    assert.doesNotMatch(src, /contact_grant|access: "(?!keiner)/);
  });

  it("Bild nur als geprüfte Daten-URL, ohne innerHTML, und Leer-Zustände", () => {
    assert.match(src, /accept: "image\/png,image\/jpeg,image\/webp"/);
    assert.match(src, /reader\.readAsDataURL\(file\)/);
    assert.match(src, /if \(file\.size > MAX_IMAGE\)/);
    assert.doesNotMatch(src, /innerHTML/);
    assert.match(src, /"Noch keine Kontakte\."/);
    assert.match(src, /Kontakte sind ausgeschaltet/);
  });

  it("ein offenes Formular überlebt neue Listen (Eingaben gehen nicht verloren)", () => {
    assert.match(src, /contacts = data;\s*renderContacts\(ctx\);\s*if \(!editing\) renderForm\(ctx\);/);
  });
});

describe("Antwort-Traces (Vorschlag a, 2026-11-16)", () => {
  const src = panelSources["renderer/panel-traces.js"];

  it("liegt im Bereich Verlauf, holt die Liste beim Öffnen und hört auf neue Antworten", () => {
    const verlauf = html.slice(html.indexOf('aria-label="Verlauf"'), html.indexOf('<div class="rail-group meta">Marktplatz</div>'));
    assert.match(verlauf, /data-panel="traces"/);
    assert.match(src, /register\("traces"/);
    assert.match(src, /messages: \["traces_info", "message"\]/);
    assert.match(src, /data\.type === "message" && data\.role === "trinity"\) \{\s*ctx\.send\(\{ type: "traces_get" \}\);/);
    assert.match(src, /open\(ctx\) \{[\s\S]*ctx\.send\(\{ type: "traces_get" \}\);/);
  });

  it("zeigt nur Zeit, Absicht, Modell, Schleuse und Dauer — nie Frage oder Antwort", () => {
    for (const field of ["t.at", "t.intent", "t.model", "t.gate", "t.ms", "t.where"]) assert.ok(src.includes(field), field);
    assert.doesNotMatch(src, /t\.(text|question|answer|content|prompt)\b/);
  });
});

describe("Operations Center (Produktreife Schritt 5a, Zieldatei 46.4)", () => {
  const src = panelSources["renderer/panel-ops.js"];

  it("ist ein echtes Panel im Bereich Agenten, holt die Liste beim Öffnen und bei Zustandswechseln", () => {
    assert.match(html, /class="rail-btn nav2-only"[^>]*data-panel="ops"[^>]*id="nav2-ops-btn"/);
    assert.match(src, /register\("ops"/);
    assert.match(src, /messages: \["ops_info", "task_update", "workflows_info", "task_control_result", "workflow_error", "context_info"\]/);
    assert.match(src, /open\(ctx\) \{[\s\S]*ctx\.send\(\{ type: "ops_get" \}\);/);
    assert.doesNotMatch(src, /GEPLANT|Kommt bald|comingSoon/);
  });

  it("Freigaben nur über die Inbox, Knöpfe nur mit vorhandenen Nachrichten", () => {
    assert.match(src, /getElementById\("nav2-inbox-btn"\)\?\.click\(\)/);
    const sent = new Set([...src.matchAll(/\{ type: "([a-z_]+)"/g)].map((m) => m[1]));
    assert.deepEqual([...sent].sort(), ["ops_get", "task_cancel", "task_pause", "task_resume", "task_retry", "workflow_cancel"]);
    assert.doesNotMatch(src, /workflow_(approve|reject|review)/);
  });
});

describe("Systemzustand (Produktreife Schritt 5e, Zieldatei 46.7)", () => {
  const src = panelSources["renderer/panel-health.js"];

  it("ist ein echtes Panel im Bereich System, prüft beim Öffnen und auf Knopfdruck", () => {
    assert.match(html, /class="rail-btn nav2-only"[^>]*data-panel="health"[^>]*id="nav2-health-btn"/);
    assert.match(src, /register\("health"/);
    assert.match(src, /messages: \["health_info"\]/);
    assert.match(src, /open\(ctx\) \{[\s\S]*ctx\.send\(\{ type: "health_get" \}\);/);
    assert.doesNotMatch(src, /GEPLANT|Kommt bald|comingSoon/);
  });

  it("nur lesend: schickt nichts außer health_get", () => {
    const sent = new Set([...src.matchAll(/\{ type: "([a-z_]+)"/g)].map((m) => m[1]));
    assert.deepEqual([...sent], ["health_get"]);
  });
});

describe("Workflow-Pilot (Vorschlag c, 2026-11-16)", () => {
  const src = panelSources["renderer/panel-workflows.js"];

  it("holt die Liste beim Öffnen, hört auf Liste, Start, Fehler und Kontext", () => {
    assert.match(src, /register\("workflows"/);
    assert.match(src, /messages: \["workflows_info", "workflow_started", "workflow_error", "context_info", "workflow_preview_info"\]/);
    assert.match(src, /open\(ctx\) \{[\s\S]*ctx\.send\(\{ type: "workflows_get" \}\);/);
    assert.doesNotMatch(src, /GEPLANT|Kommt bald|comingSoon/);
  });

  it("startet nur den Recherche-Bericht und entscheidet nur über workflow_decide/workflow_cancel", () => {
    assert.match(src, /ctx\.send\(\{ type: "workflow_start", kind: "research", topic \}\)/);
    assert.match(src, /type: "workflow_decide", id: item\.id, accept: true \}/);
    assert.match(src, /type: "workflow_decide", id: item\.id, accept: false, reason: reason\.value \}/);
    assert.match(src, /type: "workflow_cancel", id: item\.id \}/);
    assert.match(src, /if \(item\.status === "review"\)/, "Annehmen/Zurückweisen nur im Status review");
  });

  it("zeigt nur die Workflows des aktiven Kontexts", () => {
    assert.match(src, /items\.filter\(\(i\) => i\.context === ctxName\)/);
    assert.match(src, /ctxName = data\.context === "work" \? "work" : "personal"/);
  });

  it("zeigt, wo zusammengefasst wird, nur so wie das Backend es meldet (18.4)", () => {
    assert.equal((src.match(/if \(typeof data\.processing === "string"\) processing = data\.processing;/g) || []).length, 2,
      "aus workflows_info und context_info");
    assert.match(src, /Zusammenfassung: \$\{processing\}/);
    assert.match(src, /item\.location \? h\("div"[\s\S]*Verarbeitet: \$\{item\.location\}/);
    assert.doesNotMatch(src, /Sucht lokal zusammengefasst/, "im Work-Kontext kann ein freigegebener Anbieter zusammenfassen");
  });
});

describe("Agentenverwaltung (27.3, 28.1, 2026-11-18)", () => {
  const src = panelSources["renderer/panel-agents.js"];

  it("holt Agenten und Audit beim Öffnen und hört nur auf seine Antworten", () => {
    assert.match(src, /register\("agents"/);
    assert.match(src, /messages: \["agents_info", "agent_test", "agent_export", "audit_info", "agent_run", "agent_runs"\]/);
    assert.match(src, /ctx\.send\(\{ type: "agents_get" \}\);/);
    assert.match(src, /ctx\.send\(\{ type: "audit_get" \}\);/);
  });

  it("eingebaute Agenten sind nur lesbar: Bearbeiten und Status nur für eigene", () => {
    assert.match(src, /if \(!agent\.builtin\) \{[\s\S]*openForm\(agent\)[\s\S]*op: "status"/);
  });

  it("schreibt nur über agent_save/agent_op, nie direkt settings_update", () => {
    assert.match(src, /type: "agent_save", agent: \{/);
    for (const op of ["test", "duplicate", "export", "status", "restore", "import", "run"]) assert.match(src, new RegExp(`op: "${op}"`), op);
    assert.doesNotMatch(src, /settings_update/);
  });

  it("Schritt 20: Starten nur für eigene, aktive Agenten; Zeitplan im Formular; letzter Lauf auf der Karte", () => {
    assert.match(src, /if \(agent\.builtin \|\| agent\.status !== "active"\) return null;/);
    assert.match(src, /op: "run", id: agent\.id, input: input\.value/);
    assert.match(src, /schedule: f\.time\.value \? \{ time: f\.time\.value, days: picked\(f\.days\) \} : null/);
    assert.match(src, /type: "time"/);
    assert.match(src, /data-run-for/);
    assert.doesNotMatch(src, /Prototyp: eigene Agenten laufen noch nicht/);
  });

  it("Schritt 23: feste Abnahme im Formular, Laufprotokoll auf der Karte, nie „null“ als Text", () => {
    assert.match(src, /checks: \{ min_chars: Number\(f\.minChars\.value\), max_chars: Number\(f\.maxChars\.value\)/);
    assert.match(src, /json: picked\(f\.json\)\.includes\("json"\)/);
    assert.match(src, /if \(data\.run_log\) runLog = data\.run_log;/);
    assert.match(src, /Laufprotokoll \(\$\{log\.length\}\)/);
    assert.match(src, /box\.append\(\.\.\.\[/);
    assert.doesNotMatch(src, /for \(const id of Object\.keys\(runs\)\) showRun\(id\);/);
  });

  it("Schritt 24: Schlüsselzugriffe in eigener Liste, nie der Wert", () => {
    assert.match(src, /renderAudit\(view\.keys, Array\.isArray\(data\.keys\) \? data\.keys : \[\]/);
    assert.match(src, /renderAudit\(view\.audit, Array\.isArray\(data\.entries\)/);
    assert.match(src, /data\.type === "audit_info" && view/);
    assert.match(src, /Nie der Wert\./);
  });
});
