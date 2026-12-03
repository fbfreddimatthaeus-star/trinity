"use strict";

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const DASHBOARD_STATIC = path.join(__dirname, "..", "..", "backend", "dashboard", "static");
const Dock = require(path.join(DASHBOARD_STATIC, "dock-bridge.js"));

function fakeWindow({ embedded = true } = {}) {
  const listeners = new Map();
  const posted = [];
  const parent = embedded
    ? { postMessage: (msg, targetOrigin) => posted.push({ msg, targetOrigin }) }
    : null;
  const win = {
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, []);
      listeners.get(type).push(fn);
    },
    removeEventListener(type, fn) {
      const list = listeners.get(type) || [];
      listeners.set(type, list.filter((item) => item !== fn));
    },
    dispatchMessage(event) {
      for (const fn of listeners.get("message") || []) fn(event);
    },
  };
  win.parent = embedded ? parent : win;
  return { win, parent, posted, listeners };
}

describe("dock-bridge.js — Trinity Dock Protocol v1.0", () => {
  it("sendet trinity-dock:ready beim Mounten im Iframe strikt an expectedWorkspaceOrigin", () => {
    const { win, posted } = fakeWindow({ embedded: true });
    const bridge = Dock.create({ expectedOrigin: "http://127.0.0.1:3000/", win });
    assert.equal(bridge.isEmbedded(), true);
    assert.equal(bridge.expectedOrigin(), "http://127.0.0.1:3000");
    assert.deepEqual(posted, [
      { msg: { type: "trinity-dock:ready" }, targetOrigin: "http://127.0.0.1:3000" },
    ]);
    bridge.destroy();
  });

  it("bleibt im Standalone-Modus (window.parent === window) komplett passiv", () => {
    const { win, posted } = fakeWindow({ embedded: false });
    const bridge = Dock.create({ expectedOrigin: "http://127.0.0.1:3000", win });
    assert.equal(bridge.isEmbedded(), false);
    assert.equal(posted.length, 0);
    assert.equal(bridge.notify("Test"), false);
    assert.equal(bridge.navigate("/projects/1"), false);
    assert.equal(bridge.openTask("task_1"), false);
  });

  it("akzeptiert trinity-dock:context nur von exakt expectedWorkspaceOrigin und lehnt fremde Origins ab", () => {
    const { win, parent } = fakeWindow({ embedded: true });
    const received = [];
    const bridge = Dock.create({
      expectedOrigin: "http://127.0.0.1:3000",
      win,
      onContext: (ctx) => received.push(ctx),
    });

    // Fremder Origin und falsche Source müssen verworfen werden
    win.dispatchMessage({
      origin: "https://evil.example",
      source: parent,
      data: { type: "trinity-dock:context", protocolVersion: "1.0", connectionId: "bad" },
    });
    win.dispatchMessage({
      origin: "http://127.0.0.1:3000",
      source: {},
      data: { type: "trinity-dock:context", protocolVersion: "1.0", connectionId: "wrong-source" },
    });
    assert.equal(bridge.getContext(), null);
    assert.equal(received.length, 0);

    // Gültiger Kontext vom erwarteten Workspace-Origin
    win.dispatchMessage({
      origin: "http://127.0.0.1:3000",
      source: parent,
      data: {
        type: "trinity-dock:context",
        protocolVersion: "1.0",
        connectionId: "conn_42",
        organization: { id: "org_1", name: "Acme", slug: "acme" },
        user: { id: "u_1", displayName: "Frederik", role: "owner" },
        activeContext: { id: "ctx_1", label: "Work", scope: "org" },
      },
    });
    assert.equal(received.length, 1);
    assert.deepEqual(bridge.getContext(), {
      protocolVersion: "1.0",
      connectionId: "conn_42",
      organization: { id: "org_1", name: "Acme", slug: "acme" },
      user: { id: "u_1", displayName: "Frederik", role: "owner" },
      activeContext: { id: "ctx_1", label: "Work", scope: "org" },
    });
    bridge.destroy();
  });

  it("sendet notify, navigate (nur relative Pfade mit /) und open-task korrekt", () => {
    const { win, posted } = fakeWindow({ embedded: true });
    const bridge = Dock.create({ expectedOrigin: "http://127.0.0.1:3000", win });
    posted.length = 0;

    assert.equal(bridge.notify("Status aktualisiert"), true);
    assert.equal(bridge.notify("   "), false);

    assert.equal(bridge.navigate("/projects/trinity-core"), true);
    for (const badPath of ["https://evil.com", "//evil.com", "projects/relative", "/bad\npath", ""]) {
      assert.equal(bridge.navigate(badPath), false, badPath);
    }

    assert.equal(bridge.openTask("task-99"), true);
    assert.equal(bridge.openTask(""), false);

    assert.deepEqual(posted, [
      { msg: { type: "trinity-dock:notify", message: "Status aktualisiert" }, targetOrigin: "http://127.0.0.1:3000" },
      { msg: { type: "trinity-dock:navigate", path: "/projects/trinity-core" }, targetOrigin: "http://127.0.0.1:3000" },
      { msg: { type: "trinity-dock:open-task", taskId: "task-99" }, targetOrigin: "http://127.0.0.1:3000" },
    ]);
    bridge.destroy();
  });

  it("Dashboard HTML lädt dock-bridge.js vor app.js und hat dock-embedded Regeln", () => {
    const html = fs.readFileSync(path.join(DASHBOARD_STATIC, "index.html"), "utf-8");
    const appJs = fs.readFileSync(path.join(DASHBOARD_STATIC, "app.js"), "utf-8");
    assert.ok(html.indexOf('src="/dock-bridge.js"') !== -1);
    assert.ok(html.indexOf('src="/dock-bridge.js"') < html.indexOf('src="/app.js"'));
    assert.match(html, /id="dock-banner"/);
    assert.match(html, /body\.dock-embedded/);
    assert.match(appJs, /\/api\/dock\/config/);
    assert.match(appJs, /TrinityDock\.create/);
  });
});
