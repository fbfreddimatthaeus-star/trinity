(function (root, factory) {
  // Läuft im Browser (window.TrinityTour) UND in Node (require) — ohne Browser testbar (electron/test/tour.test.js).
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.TrinityTour = factory();
  }
})(typeof self !== "undefined" ? self : this, function () {
  // Anhang D.8 (D.10 Schritt 4a): Untertitel-Leiste der Kurztour. Die Texte kommen fest aus backend/services/tour.py,
  // hier wird nur angezeigt: Schritt x/y, Untertitel, „Überspringen“ immer sichtbar, und die Stelle im HUD, um die
  // es geht, wird hervorgehoben (zeigen statt erzählen — auslösen tut der Nutzer selbst).
  // DOM nur über createElement/textContent, nie innerHTML.
  const TARGETS = { core: "core-wrap", composer: "composer", mic: "mic-btn", discover: "discover-btn",
    activity: "rr-activity", builder: "builder-link", addons: "addons-btn", models: "models-btn" };

  function create(doc, opts = {}) {
    let bar = null;
    let highlighted = null;

    function unmark() {
      if (highlighted) highlighted.classList.remove("tour-highlight");
      highlighted = null;
    }

    function ensureBar() {
      if (bar) return bar;
      bar = doc.createElement("div");
      bar.id = "tour-bar";
      bar.className = "tour-bar";
      bar.setAttribute("role", "status");
      bar.setAttribute("aria-live", "polite");
      const count = doc.createElement("span");
      count.className = "tour-count";
      const text = doc.createElement("span");
      text.className = "tour-text";
      const skip = doc.createElement("button");
      skip.type = "button";
      skip.className = "tour-skip";
      skip.textContent = "Überspringen";
      skip.addEventListener("click", () => {
        if (typeof opts.onSkip === "function") opts.onSkip();
        end();
      });
      bar.append(count, text, skip);
      // in #panel: dort hängen die Farb-Variablen (Rundgang 2026-11-09: an body war die Leiste kaum lesbar)
      (doc.getElementById("panel") || doc.body).appendChild(bar);
      return bar;
    }

    function step(data) {
      if (!data || typeof data.text !== "string") return;
      const node = ensureBar();
      node.children[0].textContent = `${Number(data.index) + 1}/${Number(data.total) || 1}`;
      node.children[1].textContent = data.text;
      node.classList.toggle("waiting", Boolean(data.waits));
      unmark();
      const target = TARGETS[data.highlight] && doc.getElementById(TARGETS[data.highlight]);
      if (target) {
        target.classList.add("tour-highlight");
        highlighted = target;
      }
    }

    function end() {
      unmark();
      if (bar && bar.parentNode) bar.parentNode.removeChild(bar);
      bar = null;
    }

    return { step, end, isOpen: () => Boolean(bar) };
  }

  return { create, TARGETS };
});
