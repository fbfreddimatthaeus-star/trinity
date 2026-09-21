(function (root, factory) {
  // Läuft im Browser (window.TrinityAnswerMeta) UND in Node (require) — die
  // Formatierung ist so ohne Browser testbar (electron/test/block3.test.js).
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.TrinityAnswerMeta = factory();
  }
})(typeof self !== "undefined" ? self : this, function () {
  // Beta-Vorbereitung 3.2/3.3 — die kleine Zeile unter Trinitys Antwort:
  //   "qwen2.5:14b · lokal · ~240 Tokens"   bzw.   "claude-sonnet · API · ~1200 Tokens"
  // Das Backend liefert `model_label` und `tokens` nur, wenn ui.show_model_label /
  // ui.show_token_count in settings.json an sind — fehlt ein Feld, fehlt sein Teil
  // der Zeile; fehlen beide, gibt es keine Zeile. `tokens` ist die Länge der
  // ANTWORT; was Frage und Gedächtnis dazu beigetragen haben (`tokens_in`), steht im Tooltip.
  function isCount(value) {
    return typeof value === "number" && Number.isFinite(value) && value >= 0;
  }

  function format(data) {
    if (!data || typeof data !== "object") return null;
    const parts = [];
    if (typeof data.model_label === "string" && data.model_label.trim()) parts.push(data.model_label.trim());
    const hasTokens = isCount(data.tokens) && data.tokens > 0;
    if (hasTokens) parts.push(`~${Math.round(data.tokens)} Tokens`);
    if (parts.length === 0) return null;

    let title = "";
    if (hasTokens && isCount(data.tokens_in)) {
      title = `Antwort ${Math.round(data.tokens)} Tokens · Eingabe (Frage + Gedächtnis) ${Math.round(data.tokens_in)} Tokens`;
    }
    return { text: parts.join(" · "), title };
  }

  return { format };
});
