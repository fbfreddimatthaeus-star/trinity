"use strict";

// HUD Nocturne (2026-11-16, Schritt H3): Bereich „Workflows“ der Navigation nach Zieldatei v6.0 21.2.
// Eine Workflow Engine gibt es noch nicht (Zieldatei 17, Kennzeichnung GEPLANT; Vertrag als Vorschlag in
// docs/architecture/adr/0004-task-contract.md). Das Panel sagt das ehrlich und führt zu dem, was es heute
// schon gibt: Ziele, Schlaf-Aufgaben und die Hintergrund-Aufgaben in der Stage. Kein Backend-Aufruf.
(() => {
  const P = window.TrinityPanels;
  if (!P) return;
  const { h } = P;

  function jump(ctx, id, label) {
    return h("button", { class: "sp-btn", type: "button", text: label, on: { click: () => ctx.openPanel(id) } });
  }

  P.register("workflows", {
    title: "Workflows",
    subtitle: "Geplant (Zieldatei 17) — heute über Ziele und Aufgaben",
    messages: [],
    open(ctx) {
      ctx.body.append(
        P.section("Stand", [
          h("div", { class: "sp-row" }, [P.badge("GEPLANT", "warn"), h("span", { class: "sp-muted sp-small", text: "Zieldatei 17: Aufgaben- und Workflow-Lebenszyklus" })]),
          h("div", { class: "sp-muted", text: "Feste, nachvollziehbare Abläufe mit Zuständen, Freigaben und Bericht gibt es noch nicht. Der Vorschlag dazu steht in docs/architecture/adr/0004-task-contract.md und wartet auf deine Entscheidung." }),
        ]),
        P.section("Was es heute gibt", [
          h("ul", { class: "sp-list" }, [
            h("li", { text: "Ziele: Trinity schlägt Schritte vor, du gibst sie frei." }),
            h("li", { text: "Schlaf: Aufgaben für die Nacht, mit Bericht am Morgen." }),
            h("li", { text: "Hintergrund-Aufgaben: laufen in der Leiste über dem Gespräch, mit Pause und Abbruch." }),
          ]),
          h("div", { class: "sp-row" }, [jump(ctx, "goals", "Ziele öffnen"), jump(ctx, "sleep", "Schlaf öffnen")]),
        ])
      );
    },
  });
})();
