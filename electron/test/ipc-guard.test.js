"use strict";

// Marketplace Schritt 3c (ADR 0006 Punkt 4): Absenderprüfung über senderFrame und URL, so wie ein
// kompromittierter Renderer oder ein eingebettetes iframe sie umgehen wollte.

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

const { fromPage, fromRenderer, sizeOk, RENDERER_DIR } = require("../ipc-guard");

function fakeWindow() {
  const webContents = {};
  return { webContents, destroyed: false, isDestroyed() { return this.destroyed; } };
}

const pageUrl = (dir, page) => pathToFileURL(path.join(dir, page)).href;
const event = (sender, url, parent = null) => ({ sender, senderFrame: { url, parent } });

describe("fromPage: nur die eigene Seite im Hauptframe des eigenen Fensters", () => {
  const win = fakeWindow();
  const own = pageUrl(RENDERER_DIR, "index.html");

  it("nimmt die eigene Seite an, auch mit Anfrage, Anker und anders geschriebenem Laufwerk", () => {
    assert.equal(fromPage(event(win.webContents, own), win, "index.html"), true);
    assert.equal(fromPage(event(win.webContents, own + "?panel=x#oben"), win, "index.html"), true);
    const swapped = own.replace(/^file:\/\/\/([A-Za-z]):/, (_m, d) =>
      `file:///${d === d.toUpperCase() ? d.toLowerCase() : d.toUpperCase()}:`);
    assert.equal(fromPage(event(win.webContents, swapped), win, "index.html"), true);
  });

  it("lehnt fremden Sender, fehlenden Frame, iframe, fremde Seite und fremdes Schema ab", () => {
    assert.equal(fromPage(event({}, own), win, "index.html"), false, "anderes webContents");
    assert.equal(fromPage({ sender: win.webContents, senderFrame: null }, win, "index.html"), false, "Frame weg");
    assert.equal(fromPage(event(win.webContents, own, { url: own }), win, "index.html"), false, "iframe");
    assert.equal(fromPage(event(win.webContents, pageUrl(RENDERER_DIR, "setup.html")), win, "index.html"), false);
    assert.equal(fromPage(event(win.webContents, pageUrl(RENDERER_DIR, "../renderer2/index.html")), win,
      "index.html"), false, "Nachbarordner");
    assert.equal(fromPage(event(win.webContents, "https://example.org/index.html"), win, "index.html"), false);
    assert.equal(fromPage(event(win.webContents, "data:text/html,<p>x</p>"), win, "index.html"), false);
    assert.equal(fromPage(event(win.webContents, "kein url"), win, "index.html"), false);
    assert.equal(fromPage(event(win.webContents, own), null, "index.html"), false, "kein Fenster");
    assert.equal(fromPage(undefined, win, "index.html"), false, "kein Event");
    const gone = fakeWindow();
    gone.destroyed = true;
    assert.equal(fromPage(event(gone.webContents, own), gone, "index.html"), false, "Fenster zerstört");
  });

  it("versteht Installationspfade mit Leerzeichen und Umlauten (URL-kodiert)", () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "trinity ipc Ördner "));
    try {
      fs.mkdirSync(path.join(dir, "renderer"));
      fs.copyFileSync(path.join(__dirname, "..", "ipc-guard.js"), path.join(dir, "ipc-guard.js"));
      const copy = require(path.join(dir, "ipc-guard.js"));
      const url = pageUrl(path.join(dir, "renderer"), "shell.html");
      assert.match(url, /%20/);
      assert.equal(copy.fromPage(event(win.webContents, url), win, "shell.html"), true);
      assert.equal(copy.fromPage(event(win.webContents, own), win, "shell.html"), false);
    } finally {
      fs.rmSync(dir, { recursive: true, force: true });
    }
  });
});

describe("fromRenderer: irgendeine eigene Seite, nur im Hauptframe", () => {
  it("nimmt eigene Seiten an und lehnt iframe, fremde Ordner und fremde Schemata ab", () => {
    const frameEvent = (url, parent = null) => ({ senderFrame: { url, parent } });
    for (const page of ["index.html", "shell.html", "display.html"]) {
      assert.equal(fromRenderer(frameEvent(pageUrl(RENDERER_DIR, page))), true, page);
    }
    const own = pageUrl(RENDERER_DIR, "display.html");
    assert.equal(fromRenderer(frameEvent(own, { url: own })), false, "Stage-iframe");
    assert.equal(fromRenderer(frameEvent(pageUrl(RENDERER_DIR, "vendor/x.html"))), false, "Unterordner");
    assert.equal(fromRenderer(frameEvent(pageUrl(path.dirname(RENDERER_DIR), "main.html"))), false, "Elternordner");
    assert.equal(fromRenderer(frameEvent("https://example.org/display.html")), false);
    assert.equal(fromRenderer({ senderFrame: null }), false);
    assert.equal(fromRenderer(undefined), false);
  });
});

describe("Log: Ablehnung aus dem eigenen Fenster ist ein Angriffszeichen", () => {
  it("loggt iframe und fremde URL im eigenen Fenster, nicht ein anderes eigenes Fenster", (t) => {
    const warn = t.mock.method(console, "warn", () => {});
    const win = fakeWindow();
    const own = pageUrl(RENDERER_DIR, "index.html");
    fromPage(event(win.webContents, own, { url: own }), win, "index.html");
    fromPage(event(win.webContents, "https://evil.example/x"), win, "index.html");
    assert.equal(warn.mock.callCount(), 2);
    assert.match(warn.mock.calls[0].arguments[0], /^\[ipc\] Absender abgelehnt: iframe file:/);
    assert.match(warn.mock.calls[1].arguments[0], /https:\/\/evil\.example\/x$/);
    fromPage(event({}, pageUrl(RENDERER_DIR, "setup.html")), win, "index.html");   // Wizard fragt, HUD-Prüfung zuerst
    fromPage(event(win.webContents, own), win, "index.html");
    assert.equal(warn.mock.callCount(), 2);
  });
});

describe("sizeOk: Größe als JSON gemessen", () => {
  it("lässt kleine Werte durch und hält übergroße, zirkuläre und leere ab", () => {
    assert.equal(sizeOk({ a: "x".repeat(10) }, 100), true);
    assert.equal(sizeOk({ a: "x".repeat(200) }, 100), false);
    const loop = {};
    loop.self = loop;
    assert.equal(sizeOk(loop, 1000), false, "zirkulär");
    assert.equal(sizeOk(undefined, 1000), false, "nichts");
    assert.equal(sizeOk(10n, 1000), false, "BigInt lässt sich nicht serialisieren");
  });
});
