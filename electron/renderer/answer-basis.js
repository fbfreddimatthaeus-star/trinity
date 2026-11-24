(function (root, factory) {
  // Läuft im Browser (window.TrinityAnswerBasis) UND in Node (require) — testbar ohne Browser
  // (electron/test/answer-basis.test.js).
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.TrinityAnswerBasis = factory();
  }
})(typeof self !== "undefined" ? self : this, function () {
  // Produktreife Schritt 5c (Zieldatei 46.5, PROTOTYP) — Ansicht „Grundlage“ unter einer Antwort: was im Kontext
  // stand (Fakten, frühere Gespräche, Anhänge), Modell und Weg. Das Backend löst die Verweise nach den Regeln von
  // JETZT auf; versteckte Einträge kommen ohne Text. Nur textContent, nie innerHTML — Fakten und Dateinamen sind
  // Nutzerdaten.
  function el(doc, tag, cls, text) {
    const node = doc.createElement(tag);
    if (cls) node.className = cls;
    if (text) node.textContent = text;
    return node;
  }

  function itemLine(doc, item) {
    const li = el(doc, "li", item.hidden ? "msg-basis-item hidden-item" : "msg-basis-item");
    li.appendChild(el(doc, "span", "msg-basis-kind", item.kind || "Quelle"));
    li.appendChild(el(doc, "span", "msg-basis-title", item.title || ""));
    const details = [item.detail, item.origin && `Herkunft: ${item.origin}`, item.time && `Stand: ${item.time}`,
      item.valid_until && `gültig bis ${item.valid_until}`, item.data_class].filter(Boolean);
    if (details.length) li.appendChild(el(doc, "span", "msg-basis-detail", details.join(" · ")));
    if (item.warning) li.appendChild(el(doc, "span", "msg-basis-warning", item.warning));
    return li;
  }

  function render(doc, info) {
    const box = el(doc, "div", "msg-basis");
    box.setAttribute("role", "region");
    box.setAttribute("aria-label", "Grundlage der Antwort");
    if (!info || !info.ok) {
      box.appendChild(el(doc, "p", "msg-basis-note", (info && info.message) || "Grundlage nicht verfügbar."));
      return box;
    }
    const time = typeof info.at === "string" ? info.at.slice(11, 19) : "";
    box.appendChild(el(doc, "p", "msg-basis-head",
      [info.model || "ohne Modell", info.where, info.intent, time].filter(Boolean).join(" · ")));
    if (info.answer_context && info.answer_context_label && info.answer_context_label !== info.context_label) {
      box.appendChild(el(doc, "p", "msg-basis-warning",
        `Antwort entstand im Kontext ${info.answer_context_label}, angezeigt nach den Regeln von ${info.context_label}.`));
    }
    const items = Array.isArray(info.items) ? info.items : [];
    if (items.length) {
      const list = el(doc, "ul", "msg-basis-list");
      items.forEach((item) => list.appendChild(itemLine(doc, item || {})));
      box.appendChild(list);
    }
    if (info.note) box.appendChild(el(doc, "p", "msg-basis-note", info.note));
    if (info.disclaimer) box.appendChild(el(doc, "p", "msg-basis-disclaimer", info.disclaimer));
    return box;
  }

  return { render };
});
