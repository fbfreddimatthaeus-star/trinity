"use strict";

// Junior-Modus (Zieldatei 8.4, Kriterium 9, 2026-11-12). Geöffnet über Settings → „Junior-Modus …“.
// - Zeigt offen, was der Modus tut und was immer aus ist (junior_get).
// - Elternbereich: mit der Eltern-PIN die Nutzungsübersicht sehen (junior_unlock) und Module, PIN oder den Modus selbst
//   ändern (junior_set). Das Backend prüft die PIN bei jeder Änderung (junior.py) — hier wird nichts entschieden.
// - Die Übersicht zeigt nur Zahlen (Nachrichten, aktive Minuten, Art der Anfragen), nie Gespräche.
// Alles per createElement/textContent (siehe panels.test.js), nie innerHTML.
(() => {
  const P = window.TrinityPanels;
  if (!P) return;
  const { h, clear } = P;

  let refs = null;
  let info = null;
  let usage = null;

  function pinInput(label) {
    return h("input", { class: "sp-input", type: "password",
      attrs: { "aria-label": label, placeholder: label, inputmode: "numeric", autocomplete: "off", maxlength: "12" } });
  }

  function usageBox() {
    if (!usage) return null;
    const rows = (usage.days || []).map((d) => h("div", { class: "sp-row sp-small" }, [
      h("span", { class: "sp-mono", text: d.date }),
      h("span", { text: `${d.messages} Nachrichten · ${d.minutes} min aktiv` }),
    ]));
    const kinds = Object.entries(usage.kinds || {}).map(([kind, count]) => `${kind}: ${count}`).join(" · ");
    return h("div", { class: "sp-card" }, [
      h("div", { class: "sp-card-title", text: "Nutzung der letzten 7 Tage" }),
      ...rows,
      h("div", { class: "sp-small", text: kinds || "Noch keine Anfragen." }),
      h("div", { class: "sp-muted sp-small", text: usage.note || "" }),
    ]);
  }

  function render(ctx) {
    if (!refs || !info) return;
    clear(refs.box);
    refs.box.append(h("div", { text: info.enabled ? "Der Junior-Modus ist an." : "Der Junior-Modus ist aus." }));
    refs.box.append(h("div", { class: "sp-muted sp-small", text:
      "Im Junior-Modus antwortet Trinity mit Schutzregeln (Gewalt, sexuelle Inhalte, Selbstverletzung, Drogen) und nennt bei "
      + "Anzeichen einer Krise Hilfsangebote. Eltern werden darüber nicht informiert. Das Alter ist eine Selbstauskunft — "
      + "Trinity prüft es nicht. Der Modus ist noch nicht rechtlich und fachlich geprüft." }));
    refs.box.append(h("div", { class: "sp-muted sp-small", text: `Im Junior-Modus immer aus: ${(info.fixed_off || []).join(", ")}.` }));

    const pin = pinInput(info.pin_set ? "Eltern-PIN" : "Neue Eltern-PIN (4 bis 12 Ziffern, optional)");
    const send = (change) => {
      P.status(refs.status, "Speichere …");
      ctx.send({ type: "junior_set", ...(info.pin_set ? { pin: pin.value } : (pin.value ? { new_pin: pin.value } : {})), ...change });
    };
    const toggles = (info.modules || []).map((m) => h("label", { class: "sp-row sp-small" }, [
      h("input", { type: "checkbox", attrs: { "data-module": m.name, ...(m.on ? { checked: "" } : {}) } }),
      h("span", { text: m.label }),
    ]));
    const moduleValues = () => Object.fromEntries(toggles.map((row) => {
      const box = row.querySelector("input");
      return [box.getAttribute("data-module"), box.checked];
    }));
    const children = [h("div", { class: "sp-card-title", text: "Elternbereich" })];
    if (info.pin_set) {
      children.push(h("div", { class: "sp-muted sp-small", text: "Änderungen und die Nutzungsübersicht brauchen die Eltern-PIN." }));
    } else {
      children.push(h("div", { class: "sp-muted sp-small", text: "Ohne Eltern-PIN kann jeder an diesem PC den Junior-Modus ändern." }));
    }
    children.push(pin, ...toggles, h("div", { class: "sp-row" }, [
      h("button", { class: "sp-btn primary", type: "button", text: "Module speichern", on: { click: () => send({ modules: moduleValues() }) } }),
      h("button", { class: "sp-btn", type: "button", text: info.enabled ? "Junior-Modus ausschalten" : "Junior-Modus einschalten",
        on: { click: () => {
          if (info.enabled && !window.confirm("Junior-Modus wirklich ausschalten? Die Schutzregeln gelten dann nicht mehr.")) return;
          send({ enabled: !info.enabled });
        } } }),
      ...(info.pin_set ? [h("button", { class: "sp-btn", type: "button", text: "Nutzung anzeigen",
        on: { click: () => { P.status(refs.status, "Prüfe …"); ctx.send({ type: "junior_unlock", pin: pin.value }); } } })] : []),
    ]));
    const shown = usageBox();
    if (shown) children.push(shown);
    refs.box.append(h("div", { class: "sp-card" }, children));
  }

  P.register("junior", {
    title: "Junior-Modus",
    subtitle: "Schutzregeln für unter 18 und Elternfunktionen",
    messages: ["junior_info", "junior_result", "junior_parent"],
    open(ctx) {
      const box = h("div", { class: "sp-list" }, [h("div", { class: "sp-empty", text: "Lade …" })]);
      const status = h("div", { class: "sp-status" });
      refs = { box, status };
      usage = null;
      ctx.body.append(P.section("Junior-Modus", [box, status]));
      ctx.send({ type: "junior_get" });
    },
    close() {
      refs = null;
      usage = null;                 // die Übersicht bleibt nie offen stehen
    },
    onMessage(data, ctx) {
      if (data.type === "junior_info") {
        info = data;
        render(ctx);
        return;
      }
      if (!refs) return;
      if (data.type === "junior_parent") {
        usage = data.ok ? data.usage : null;
        P.status(refs.status, data.ok ? "" : (data.message || "Das hat nicht geklappt."), data.ok ? "ok" : "err");
        render(ctx);
        return;
      }
      P.status(refs.status, data.message || "", data.ok ? "ok" : "err");
    },
  });
})();
